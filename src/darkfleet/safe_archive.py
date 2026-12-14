"""Safely extract a Sentinel-1 SAFE ZIP without path traversal or ZIP bombs."""
from __future__ import annotations

import hashlib
import json
import shutil
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

DEFAULT_MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024 * 1024
DEFAULT_MAX_FILES = 100_000
DEFAULT_MAX_COMPRESSION_RATIO = 500.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_member_path(name: str) -> PurePosixPath:
    if not isinstance(name, str) or not name or "\\" in name or name.startswith("/"):
        raise ValueError(f"Unsafe ZIP member path: {name!r}")
    path = PurePosixPath(name)
    if any(part in ("", ".", "..") for part in path.parts) or (path.parts and ":" in path.parts[0]):
        raise ValueError(f"Unsafe ZIP member path: {name!r}")
    return path


def extract_sentinel1_safe_archive(
    archive_path: str | Path,
    output_dir: str | Path,
    *,
    max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    max_files: int = DEFAULT_MAX_FILES,
    max_compression_ratio: float = DEFAULT_MAX_COMPRESSION_RATIO,
) -> dict[str, Any]:
    """Extract a SAFE ZIP into a new/empty directory and verify one manifest.safe.

    ZIP symlinks, encrypted entries, traversal paths, duplicate paths, excessive
    file counts, oversized expansion and suspicious compression ratios are refused.
    Partial extraction is removed on failure.
    """
    archive = Path(archive_path).expanduser().resolve()
    destination = Path(output_dir).expanduser().resolve()
    if not archive.is_file() or not zipfile.is_zipfile(archive):
        raise ValueError("archive_path must be a readable ZIP archive")
    for name, value in (("max_uncompressed_bytes", max_uncompressed_bytes), ("max_files", max_files)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(max_compression_ratio, (int, float)) or isinstance(max_compression_ratio, bool) or max_compression_ratio < 1:
        raise ValueError("max_compression_ratio must be at least 1")
    if destination.exists():
        if not destination.is_dir() or any(destination.iterdir()):
            raise FileExistsError(f"Extraction directory must be new or empty: {destination}")
    else:
        destination.mkdir(parents=True)
    created: list[Path] = []
    try:
        with zipfile.ZipFile(archive) as bundle:
            infos = bundle.infolist()
            files = [info for info in infos if not info.is_dir()]
            if not files or len(files) > max_files:
                raise ValueError(f"ZIP file count must be between 1 and {max_files}")
            total_size = 0
            seen: set[str] = set()
            manifest_paths: list[Path] = []
            for info in infos:
                relative = _safe_member_path(info.filename)
                normalized = relative.as_posix().rstrip("/")
                if normalized in seen:
                    raise ValueError(f"Duplicate ZIP member path: {normalized}")
                seen.add(normalized)
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise ValueError(f"ZIP symlink entries are not allowed: {info.filename}")
                if info.flag_bits & 0x1:
                    raise ValueError(f"Encrypted ZIP entries are not supported: {info.filename}")
                if info.file_size < 0 or info.compress_size < 0:
                    raise ValueError(f"Invalid ZIP member size: {info.filename}")
                if not info.is_dir():
                    total_size += info.file_size
                    ratio = info.file_size / max(info.compress_size, 1)
                    if ratio > max_compression_ratio:
                        raise ValueError(f"ZIP member compression ratio exceeds limit: {info.filename}")
                if total_size > max_uncompressed_bytes:
                    raise ValueError("ZIP expanded size exceeds configured limit")
                target = destination.joinpath(*relative.parts)
                if not target.resolve().is_relative_to(destination):
                    raise ValueError(f"ZIP member escapes extraction directory: {info.filename}")
                if relative.name.lower() == "manifest.safe":
                    manifest_paths.append(target)
            if len(manifest_paths) != 1:
                raise ValueError(f"Expected exactly one manifest.safe in SAFE archive; found {len(manifest_paths)}")
            for info in infos:
                relative = _safe_member_path(info.filename)
                target = destination.joinpath(*relative.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(info, "r") as source, target.open("xb") as sink:
                    created.append(target)
                    copied = 0
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        copied += len(chunk)
                        if copied > info.file_size or copied > max_uncompressed_bytes:
                            raise ValueError(f"ZIP member expanded beyond declared size: {info.filename}")
                        sink.write(chunk)
                    if copied != info.file_size:
                        raise ValueError(f"ZIP member size mismatch: {info.filename}")
            manifest = manifest_paths[0]
            if not manifest.is_file():
                raise ValueError("Extracted SAFE manifest is missing")
            safe_root = manifest.parent
            if not safe_root.name.upper().endswith(".SAFE"):
                raise ValueError("manifest.safe must be inside a .SAFE directory")
            return {
                "status": "extracted_and_manifest_verified",
                "archive_path": str(archive),
                "archive_bytes": archive.stat().st_size,
                "archive_sha256": _sha256(archive),
                "extraction_dir": str(destination),
                "safe_dir": str(safe_root),
                "manifest_path": str(manifest),
                "file_count": len(files),
                "expanded_bytes": total_size,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "notice": "ZIP structure and SAFE manifest placement were checked. Product integrity, scientific suitability and vessel detections were not validated.",
            }
    except Exception:
        for path in reversed(created):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for path in sorted(destination.rglob("*"), key=lambda item: len(item.parts), reverse=True):
            try:
                if path.is_dir():
                    path.rmdir()
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def write_extraction_report(result: dict[str, Any], output_path: str | Path) -> Path:
    path = Path(output_path).expanduser()
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite extraction report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
