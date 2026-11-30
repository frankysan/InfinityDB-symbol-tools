"""Revalidate trusted local raw SVG bytes using strong HTTP ETags."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

from infinity_symbol_tools.compression_cache import CompressionCache, digest, pack_body, unpack_body
from infinity_symbol_tools.source_plan import SourcePlanError

STRONG_ETAG = re.compile(r'"[!#-~]+"')


def strong_etag(value):
    return value if isinstance(value, str) and STRONG_ETAG.fullmatch(value) else None


class RawHttpCache:
    """One independently verified raw representation per exact URL."""

    def __init__(self, directory: Path):
        self.store = CompressionCache(directory, {"stage": "raw-http-v1"})

    def _key(self, url):
        return digest(("raw-http-v1\0" + url).encode("utf-8"))

    def read(self, url, validate):
        record = self.store.read(self._key(url))
        try:
            if record["url"] != url or not strong_etag(record["etag"]):
                return None
            body = unpack_body(record["body"])
            if digest(body) != record["sha256"]:
                return None
            return record["etag"], validate(body, url=url)
        except (ValueError, TypeError, KeyError):
            return None

    def remember(self, url, etag, body):
        try:
            if etag is None:
                self.store.path(self._key(url)).unlink(missing_ok=True)
            else:
                self.store.write(self._key(url), {
                    "url": url, "etag": etag, "sha256": digest(body), "body": pack_body(body),
                })
        except OSError:
            print(f"Raw HTTP cache write skipped: {url}", flush=True)

    def fetch(self, url, opener, validate):
        cached = self.read(url, validate)
        requested_etag = cached[0] if cached else None
        attempts = []
        for conditional in (True, False) if cached else (False,):
            headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache"}
            if conditional:
                headers["If-None-Match"] = requested_etag
            try:
                response = opener(Request(url, headers=headers), timeout=30)
            except HTTPError as exc:
                if exc.code not in {304, 404}:
                    raise
                response = exc
            with response:
                if response.geturl() != url:
                    raise SourcePlanError(f"Redirected SVG URL differs from pinned request: {url}")
                status = response.code
                etag = strong_etag(response.headers.get("ETag"))
                vary = response.headers.get("Vary", "")
                encoding = response.headers.get("Content-Encoding", "identity")
                directives = response.headers.get("Cache-Control", "").casefold()
                usable = (
                    all(item.strip().casefold() in {"", "accept-encoding"}
                        for item in vary.split(","))
                    and encoding.casefold() == "identity"
                    and "no-store" not in directives
                )
                attempt = {
                    "status": status, "requestedETag": requested_etag if conditional else None,
                    "responseETag": response.headers.get("ETag"),
                    "lastModified": response.headers.get("Last-Modified"),
                    "age": response.headers.get("Age"),
                    "svgBodyBytes": 0,
                }
                attempts.append(attempt)
                if status == 304:
                    if conditional and usable and etag == requested_etag:
                        body = cached[1]
                        return body, {"method": "revalidated", "sha256": digest(body),
                                      "attempts": attempts}
                    if conditional:
                        continue
                    raise SourcePlanError(f"Unexpected unconditional HTTP 304: {url}")
                if status == 404:
                    self.remember(url, None, b"")
                    return None, {"method": "unavailable", "sha256": None, "attempts": attempts}
                if status != 200:
                    raise SourcePlanError(f"Unexpected HTTP {status}: {url}")
                body = validate(response.read(), url=url)
                attempt["svgBodyBytes"] = len(body)
                self.remember(url, etag if usable else None, body)
                return body, {"method": "downloaded", "sha256": digest(body), "attempts": attempts}
        raise SourcePlanError(f"Raw HTTP acquisition did not resolve: {url}")
