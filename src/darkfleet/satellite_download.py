"""Authenticated, bounded Sentinel-1 product acquisition through CDSE OData.

The STAC item ID is treated as an exact product name, then resolved through
OData. Downloads use a fixed official HTTPS endpoint and never follow redirects
with credentials. If CDSE redirects the request, the downloader fails closed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from uuid import UUID

ODATA_PRODUCTS_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
DOWNLOAD_BASE = "https://download.dataspace.copernicus.eu/odata/v1/Products"
USER_AGENT = "DarkFleet-AI/0.1 (open-source maritime compliance research)"
DEFAULT_MAX_BYTES = 2 * 1024 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Redirect refused to protect bearer token", headers, fp)


def _opener():
    return urllib.request.build_opener(_NoRedirect())


def resolve_product_id(product_name: str, *, opener=None) -> dict[str, Any]:
    """Resolve one exact CDSE product Name to its OData UUID and metadata."""
    if not isinstance(product_name, str) or not product_name.strip() or len(product_name) > 512:
        raise ValueError("product_name must be a non-empty exact product name (max 512 characters)")
    name = product_name.strip()
    # OData string literals escape apostrophes by doubling them.
    filter_value = "Name eq '" + name.replace("'", "''") + "'"
    url = ODATA_PRODUCTS_URL + "?" + urllib.parse.urlencode({"$filter": filter_value, "$select": "Id,Name,ContentLength,Checksum"})
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    client = opener or _opener()
    with client.open(request, timeout=45) as response:
        document = json.loads(response.read().decode("utf-8"))
    rows = document.get("value") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise ValueError("CDSE OData response did not contain a product list")
    exact = [row for row in rows if isinstance(row, dict) and row.get("Name") == name]
    if len(exact) != 1:
        raise ValueError(f"Expected exactly one exact OData product match; found {len(exact)}")
    row = exact[0]
    try:
        product_id = str(UUID(str(row.get("Id"))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("CDSE returned an invalid product UUID") from exc
    return {
        "id": product_id,
        "name": name,
        "content_length": row.get("ContentLength"),
        "checksum": row.get("Checksum"),
    }


def download_sentinel1_product(
    product_name: str,
    output: Path,
    *,
    access_token: str | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    opener=None,
) -> dict[str, Any]:
    """Resolve and download a CDSE product without overwriting existing files."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 1:
        raise ValueError("max_bytes must be a positive integer")
    token = access_token if access_token is not None else os.environ.get("CDSE_ACCESS_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Set CDSE_ACCESS_TOKEN in the environment; never put credentials in command arguments")
    if any(ch in token for ch in "\r\n"):
        raise ValueError("Invalid access token")
    destination = Path(output)
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {destination}")
    product = resolve_product_id(product_name, opener=opener)
    declared = product.get("content_length")
    if declared is not None:
        try:
            declared = int(declared)
        except (TypeError, ValueError) as exc:
            raise ValueError("CDSE returned an invalid product size") from exc
        if declared < 0 or declared > max_bytes:
            raise ValueError(f"Product size {declared} exceeds configured limit {max_bytes}")
    url = f"{DOWNLOAD_BASE}({product['id']})/$value"
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token.strip()}", "User-Agent": USER_AGENT},
    )
    client = opener or _opener()
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    written = 0
    try:
        with client.open(request, timeout=120) as response:
            response_length = response.headers.get("Content-Length")
            if response_length:
                try:
                    response_length_int = int(response_length)
                except ValueError as exc:
                    raise ValueError("CDSE returned an invalid Content-Length") from exc
                if response_length_int > max_bytes:
                    raise ValueError(f"Download size {response_length_int} exceeds configured limit {max_bytes}")
            with destination.open("xb") as handle:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError(f"Download exceeded configured limit {max_bytes}; partial file removed")
                    digest.update(chunk)
                    handle.write(chunk)
        if written == 0:
            raise ValueError("CDSE returned an empty product; refusing success")
        if declared is not None and written != declared:
            raise ValueError(f"Downloaded byte count {written} did not match OData size {declared}")
    except Exception:
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "status": "downloaded",
        "product_id": product["id"],
        "product_name": product["name"],
        "path": str(destination),
        "bytes": written,
        "sha256": digest.hexdigest(),
        "retrieved_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "source_url": url,
        "notice": "Product bytes acquired from CDSE. No SAR preprocessing or vessel detection has been performed.",
    }
