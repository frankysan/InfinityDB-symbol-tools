"""Disposable text-conversion cache bound to font bytes and the converter environment."""

from __future__ import annotations

import os
import sys
from importlib.metadata import version
from pathlib import Path

from infinity_symbol_tools import compression_cache, svg_processor
from infinity_symbol_tools.snapshot_provenance import sha256_file

SUCCESS = {"CONVERTED", "CONVERTED+ALIASES", "CONVERTED+FALLBACK",
           "CONVERTED+ALIASES+FALLBACK"}
FIELDS = {"file", "status", "aliases_normalized", "warnings", "converter",
          "runtime_seconds", "error"}


def font_inventory():
    """Hash all discovered fonts, including potential substitution/fallback faces."""
    return sorted(svg_processor.discover_font_files())


def stat_inventory(paths):
    return [(str(path), info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            for path in paths if (info := path.stat())]


class ConversionCache(compression_cache.CompressionCache):
    def key(self, relative: Path, body: bytes) -> str | None:
        if not compression_cache.self_contained(body, allow_text=True):
            return None
        return compression_cache.digest(compression_cache.encoded({
            "formatVersion": 1, "context": self.context, "path": relative.as_posix(),
            "sourceSha256": compression_cache.digest(body),
        }))


def open_cache(directory, work, aliases, converter, executable, converter_version):
    root = directory.resolve()
    if root.is_relative_to(work.resolve()) or work.resolve().is_relative_to(root):
        raise ValueError("Text conversion cache must be separate from processing trees")
    # The existing font discovery contract is Windows-specific. Do not claim
    # complete font-environment identity on other platforms.
    if sys.platform != "win32" or not converter_version or not executable:
        return None, None
    try:
        paths = font_inventory()
        if not paths:
            return None, None
        stats = stat_inventory(paths)
        hashes = [(str(path), sha256_file(path)) for path in paths]
        tool = Path(executable).resolve(strict=True)
        # Inkscape's Windows console launcher and GUI executable are separate.
        tools = [tool]
        companion = tool.with_suffix(".exe")
        if companion != tool and companion.is_file():
            tools.append(companion)
        env = {name: os.environ.get(name) for name in (
            "WINDIR", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "FONTCONFIG_FILE",
            "FONTCONFIG_PATH", "INKSCAPE_PROFILE_DIR", "LANG", "LC_ALL",
        )}
        configs = [aliases]
        # Track configuration that can influence font selection and export.
        profile = env["INKSCAPE_PROFILE_DIR"]
        appdata = env["APPDATA"]
        if profile or appdata:
            directory = Path(profile) if profile else Path(appdata) / "inkscape"
            prefs = directory / "preferences.xml"
            if prefs.is_file():
                configs.append(prefs)
        fontconfig = env["FONTCONFIG_FILE"]
        if fontconfig:
            # Arbitrary external fontconfig graphs are not covered.
            return None, None
        if env["FONTCONFIG_PATH"]:
            return None, None
        context = {
            "stage": "textConversion",
            "processor": sha256_file(Path(svg_processor.__file__)),
            "cache": sha256_file(Path(compression_cache.__file__)),
            "adapter": sha256_file(Path(__file__)),
            "converter": converter,
            "converterVersion": converter_version,
            "tools": [(str(path), sha256_file(path)) for path in tools],
            "aliasesSha256": sha256_file(aliases),
            "configuration": [(str(path), sha256_file(path)) for path in configs],
            "fontFileCount": len(paths),
            "fontInventorySha256": compression_cache.digest(compression_cache.encoded(hashes)),
            "environment": env,
            "python": sys.version,
            "dependencies": {name: version(name) for name in ("fonttools", "tinycss2", "cssselect2")},
        }
        if stat_inventory(font_inventory()) != stats:
            raise ValueError("Installed fonts changed during cache fingerprinting")
    except (OSError, ValueError):
        print("Text conversion cache disabled: font/toolchain identity unavailable")
        return None, None

    def check():
        if (stat_inventory(font_inventory()) != stats
                or [(str(path), sha256_file(path)) for path in configs] != context["configuration"]
                or [(str(path), sha256_file(path)) for path in tools] != context["tools"]):
            raise ValueError("Font/converter environment changed during text conversion")

    return ConversionCache(root, context), check


def restore(cache, key, relative, destination, converter):
    if key is None:
        return None
    payload = cache.read(key)
    try:
        row = payload["row"]
        body = compression_cache.unpack_body(payload["body"])
        if (not isinstance(row, dict) or set(row) != FIELDS
                or row["file"] != relative.as_posix() or row["status"] not in SUCCESS
                or row["converter"] != converter or row["error"]
                or not all(isinstance(row[field], str) for field in FIELDS - {"runtime_seconds"})
                or not compression_cache.self_contained(body)):
            return None
    except (TypeError, ValueError, KeyError):
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(body)
    return {**row, "runtime_seconds": 0.0}


def store(cache, key, destination, row):
    if key is None or row["status"] not in SUCCESS or row["error"]:
        return
    try:
        body = destination.read_bytes()
        if compression_cache.self_contained(body):
            cache.write(key, {"body": compression_cache.pack_body(body), "row": row})
    except OSError:
        print(f"Text conversion cache write skipped: {row['file']}")
