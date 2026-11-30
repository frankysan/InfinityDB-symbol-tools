"""Local, disposable cache of successful self-contained SVG compression evidence."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def encoded(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def self_contained(body: bytes, *, allow_text: bool = False) -> bool:
    """Exclude text and dependencies whose rendering may vary outside the SVG."""
    try:
        text = body.decode("utf-8")
        root = ET.fromstring(text)
    except (UnicodeError, ET.ParseError):
        return False
    lower = text.casefold()
    if any(token in lower for token in ("<!doctype", "<!entity", "<?xml-stylesheet", "@import")):
        return False
    if root.tag.rsplit("}", 1)[-1] != "svg":
        return False

    def local_urls(value: str) -> bool:
        # CSS escaping and comments may conceal external dependencies.
        if "\\" in value or "@import" in value.casefold() or "/*" in value:
            return False
        return all(match.strip().strip("\'\"").startswith("#")
                   for match in re.findall(r"url\s*\(([^)]*)\)", value, re.IGNORECASE))

    if not local_urls(text):
        return False
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].casefold()
        if tag in {"foreignobject", "script", "image"} or (
            not allow_text and tag in {"text", "tspan", "textpath", "flowroot"}
        ):
            return False
        if tag == "style" and not local_urls("".join(element.itertext())):
            return False
        for name, value in element.attrib.items():
            key = name.rsplit("}", 1)[-1].casefold()
            if (key == "base" or (key in {"href", "src"} and not value.startswith("#"))
                    or not local_urls(value)):
                return False
    return True


class CompressionCache:
    """Content-addressed entries; missing/corrupt entries are ordinary cache misses."""

    def __init__(self, directory: Path, context: dict[str, Any]):
        self.directory = directory
        self.context = context

    def key(self, relative: Path, body: bytes) -> str | None:
        if not self_contained(body):
            return None
        return digest(encoded({
            "formatVersion": 1, "context": self.context,
            "path": relative.as_posix(), "sourceSha256": digest(body),
        }))

    def path(self, key: str) -> Path:
        return self.directory / key[:2] / (key + ".json")

    def read(self, key: str) -> dict | None:
        path = self.path(key)
        try:
            if path.is_symlink():
                return None
            record = json.loads(path.read_bytes())
            payload = record["payload"]
            if record["key"] != key or record["sha256"] != digest(encoded(payload)):
                return None
            return payload
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def write(self, key: str, payload: dict) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = encoded({"key": key, "payload": payload, "sha256": digest(encoded(payload))})
        # Each worker writes a complete temporary file, then atomically replaces
        # the disposable entry. Concurrent readers see old or new complete bytes.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(record)
        try:
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def pack_body(body: bytes) -> str:
    return base64.b64encode(body).decode("ascii")


def unpack_body(value: str) -> bytes:
    return base64.b64decode(value, validate=True)
