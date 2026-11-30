"""Local cache of successful decoded RGBA hashes for self-contained SVGs."""

from __future__ import annotations

import re
import sys
from importlib.metadata import version
from pathlib import Path

from infinity_symbol_tools import compression_cache
from infinity_symbol_tools.snapshot_provenance import sha256_file

HEX_DIGEST = re.compile(r"[0-9a-f]{64}")


def open_cache(
    directory: Path, input_root: Path, output_root: Path, reports_root: Path,
    renderer: str, executable: str, renderer_version: str, render_size: int,
) -> compression_cache.CompressionCache | None:
    root = directory.resolve()
    for path in (input_root, output_root, reports_root):
        path = path.resolve()
        if root.is_relative_to(path) or path.is_relative_to(root):
            raise ValueError("Duplicate cache must be separate from input and output trees")
    if renderer != "resvg" or not renderer_version or renderer_version == "unknown":
        return None
    try:
        tool = Path(executable).resolve(strict=True)
        processor = Path(__file__).with_name("svg_processor.py")
        context = {
            "stage": "duplicateRender",
            "processor": sha256_file(processor),
            "cache": sha256_file(Path(compression_cache.__file__)),
            "adapter": sha256_file(Path(__file__)),
            "python": sys.version,
            "platform": sys.platform,
            "pillow": version("Pillow"),
            "renderer": renderer,
            "rendererVersion": renderer_version,
            "rendererPath": str(tool),
            "rendererSha256": sha256_file(tool),
            "renderSize": render_size,
        }
    except (OSError, ValueError):
        print("Duplicate cache disabled: toolchain identity unavailable")
        return None
    return compression_cache.CompressionCache(root, context)


def read_hash(cache: compression_cache.CompressionCache, key: str) -> str | None:
    record = cache.read(key)
    if not isinstance(record, dict) or set(record) != {"rgbaSha256"}:
        return None
    value = record["rgbaSha256"]
    return value if isinstance(value, str) and HEX_DIGEST.fullmatch(value) else None


def write_hash(cache: compression_cache.CompressionCache, key: str, visual_hash: str) -> None:
    if not HEX_DIGEST.fullmatch(visual_hash):
        return
    try:
        cache.write(key, {"rgbaSha256": visual_hash})
    except OSError:
        print(f"Duplicate render cache write skipped: {key}")
