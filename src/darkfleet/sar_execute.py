"""Execute a prepared Sentinel-1 SNAP GPT graph with audit logs and output checks.

The wrapper does not download data or install SNAP. It invokes an existing
SNAP Graph Processing Tool executable and verifies that the requested output
is a non-empty TIFF before reporting success.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path


def _is_tiff(path: Path) -> bool:
    with path.open("rb") as handle:
        signature = handle.read(4)
    return signature in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def run_sentinel1_snap_graph(
    graph_path: str | Path,
    input_manifest: str | Path,
    output_geotiff: str | Path,
    log_path: str | Path,
    *,
    map_projection: str,
    gpt_executable: str = "gpt",
    timeout_seconds: int = 7200,
) -> dict[str, object]:
    """Run SNAP GPT without a shell and return a provenance-rich run report."""
    graph = Path(graph_path).expanduser().resolve()
    manifest = Path(input_manifest).expanduser().resolve()
    output = Path(output_geotiff).expanduser().resolve()
    log = Path(log_path).expanduser().resolve()

    if not graph.is_file():
        raise ValueError(f"SNAP graph does not exist: {graph}")
    if not manifest.is_file() or manifest.name.lower() != "manifest.safe":
        raise ValueError("input must be an existing manifest.safe")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    if log.exists():
        raise FileExistsError(f"Refusing to overwrite existing log: {log}")
    if not isinstance(map_projection, str) or not map_projection.startswith("EPSG:"):
        raise ValueError("map_projection must be an explicit EPSG code")
    if not isinstance(timeout_seconds, int) or timeout_seconds < 1 or timeout_seconds > 86400:
        raise ValueError("timeout_seconds must be an integer from 1 to 86400")
    executable = shutil.which(gpt_executable)
    if executable is None:
        candidate = Path(gpt_executable).expanduser()
        if candidate.is_file():
            executable = str(candidate.resolve())
        else:
            raise FileNotFoundError(
                f"SNAP GPT executable '{gpt_executable}' was not found; install ESA SNAP/S1TBX and add gpt to PATH"
            )

    output.parent.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [
        executable, str(graph),
        f"-Pinput={manifest}",
        f"-Poutput={output}",
        f"-PmapProjection={map_projection}",
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_seconds, check=False,
        )
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        log_content = (
            "COMMAND: " + " ".join(command) + "\n"
            + f"RETURN_CODE: {completed.returncode}\n"
            + "\n--- STDOUT ---\n" + stdout
            + "\n--- STDERR ---\n" + stderr
        )
        with log.open("x", encoding="utf-8") as handle:
            handle.write(log_content)
        if completed.returncode != 0:
            if output.exists():
                output.unlink()
            raise RuntimeError(
                f"SNAP GPT failed with exit code {completed.returncode}; see log {log}"
            )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        with log.open("x", encoding="utf-8") as handle:
            handle.write(
                "COMMAND: " + " ".join(command) + "\n"
                + f"TIMEOUT_SECONDS: {timeout_seconds}\n"
                + "\n--- STDOUT ---\n" + stdout
                + "\n--- STDERR ---\n" + stderr
            )
        if output.exists():
            output.unlink()
        raise RuntimeError(f"SNAP GPT exceeded {timeout_seconds}s; see log {log}") from exc

    if not output.is_file() or output.stat().st_size < 8 or not _is_tiff(output):
        if output.exists():
            output.unlink()
        raise RuntimeError(
            f"SNAP GPT returned success but did not create a valid non-empty TIFF; inspect {log}"
        )

    digest = hashlib.sha256()
    with output.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "status": "processed",
        "graph_path": str(graph),
        "input_manifest": str(manifest),
        "output_geotiff": str(output),
        "output_bytes": output.stat().st_size,
        "output_sha256": digest.hexdigest(),
        "log_path": str(log),
        "map_projection": map_projection,
        "command": command,
        "notice": "SNAP GPT exited successfully and produced a TIFF-signature-validated output. Scientific quality and vessel detections still require independent validation.",
    }
