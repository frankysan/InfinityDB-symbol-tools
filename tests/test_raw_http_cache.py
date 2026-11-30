"""Strong ETag revalidation is explicit, per-URL and never caches missing assets."""

import io
import json
from email.message import Message
from urllib.error import HTTPError

import pytest

from infinity_symbol_tools.raw_acquisition import acquire_raw_symbols
from infinity_symbol_tools.source_plan import SourcePlanError
from test_raw_acquisition import CUBE_SVG, CUBE_URL, STAMP, UNIT_SVG, UNIT_URL, Response, _setup


class Server:
    def __init__(self):
        self.assets = {CUBE_URL: (CUBE_SVG, '"cube1"'), UNIT_URL: (UNIT_SVG, '"unit1"')}
        self.requests = []
        self.bad_304 = None
        self.extra_headers = {}

    def __call__(self, request, *, timeout):
        assert timeout == 30
        url = request.full_url
        sent = request.get_header("If-none-match")
        assert request.get_header("Accept-encoding") == "identity"
        self.requests.append((url, sent))
        headers = Message()
        if url not in self.assets:
            raise HTTPError(url, 404, "Missing", headers, io.BytesIO())
        body, tag = self.assets[url]
        if tag is not None:
            headers["ETag"] = tag
        for key, value in self.extra_headers.items():
            headers[key] = value
        if sent and sent == tag:
            if self.bad_304 == "missing":
                del headers["ETag"]
            elif self.bad_304 == "different":
                headers.replace_header("ETag", '"different"')
            raise HTTPError(url, 304, "Not Modified", headers, io.BytesIO())
        response = Response(url, body)
        response.code = 200
        response.headers = headers
        return response


@pytest.fixture
def runs(tmp_path):
    army, plan = _setup(tmp_path)
    server = Server()
    cache = tmp_path / "cache"

    def run(name):
        result = acquire_raw_symbols(
            plan, army, tmp_path / name, tmp_path / name, acquired_at=STAMP,
            opener=server, delay=0, project_root=tmp_path, http_cache=cache,
        )
        diagnostics = json.loads(result.archive.with_suffix(".http-cache.json").read_text())
        return result, diagnostics

    return run, server, cache


def test_cold_warm_changed_and_missing_recovery(runs):
    run, server, _ = runs
    cold, first = run("cold")
    assert first["downloaded"] == 2
    assert first["svgBodyBytes"] == len(CUBE_SVG) + len(UNIT_SVG)
    assert first["httpRequests"] == 2
    warm, second = run("warm")
    assert second["revalidated"] == 2 and second["svgBodyBytes"] == 0
    assert cold.archive.read_bytes() == warm.archive.read_bytes()
    assert server.requests[-2:] == [(CUBE_URL, '"cube1"'), (UNIT_URL, '"unit1"')]
    server.assets[CUBE_URL] = (CUBE_SVG + b"\n", '"cube2"')
    del server.assets[UNIT_URL]
    changed, third = run("changed")
    assert third["downloaded"] == 1 and third["unavailable"] == 1
    assert changed.archive.read_bytes() != cold.archive.read_bytes()
    server.assets[UNIT_URL] = (UNIT_SVG, '"unit1"')
    _, fourth = run("recovered")
    assert fourth["downloaded"] == fourth["revalidated"] == 1
    assert server.requests[-1] == (UNIT_URL, None)


@pytest.mark.parametrize("bad", ["missing", "different"])
def test_unverifiable_304_retries_unconditionally(runs, bad):
    run, server, _ = runs
    run("cold")
    server.bad_304 = bad
    _, report = run("warm")
    assert report["httpRequests"] == 4
    assert report["downloaded"] == 2 and report["revalidated"] == 0
    assert server.requests[-4:] == [
        (CUBE_URL, '"cube1"'), (CUBE_URL, None), (UNIT_URL, '"unit1"'), (UNIT_URL, None),
    ]


def test_corrupt_cache_entry_is_downloaded(runs):
    run, server, cache = runs
    run("cold")
    next(cache.rglob("*.json")).write_bytes(b"corrupt")
    _, report = run("warm")
    assert report["revalidated"] == report["downloaded"] == 1
    assert sum(tag is None for _, tag in server.requests[-2:]) == 1


@pytest.mark.parametrize("etag", ['W/"weak"', None, "unquoted"])
def test_no_strong_validator_never_reuses(runs, etag):
    run, server, _ = runs
    server.assets[CUBE_URL] = (CUBE_SVG, etag)
    run("cold")
    _, report = run("warm")
    assert report["downloaded"] == report["revalidated"] == 1
    assert server.requests[-2] == (CUBE_URL, None)


@pytest.mark.parametrize("headers", [{"Vary": "*"}, {"Cache-Control": "no-store"}])
def test_ineligible_http_response_never_reuses(runs, headers):
    run, server, _ = runs
    server.extra_headers = headers
    run("cold")
    _, report = run("warm")
    assert report["downloaded"] == 2 and report["revalidated"] == 0


def test_non_svg_cannot_replace_verified_raw_body(runs):
    run, server, _ = runs
    run("cold")
    server.assets[CUBE_URL] = (b"<html/>", '"bad"')
    with pytest.raises(SourcePlanError, match="Invalid SVG"):
        run("invalid")


def test_unconditional_304_cannot_publish(tmp_path):
    army, plan = _setup(tmp_path)
    def unexpected(request, *, timeout):
        raise HTTPError(request.full_url, 304, "Not Modified", Message(), io.BytesIO())
    with pytest.raises(SourcePlanError, match="Unexpected unconditional"):
        acquire_raw_symbols(
            plan, army, tmp_path / "out", tmp_path / "out", acquired_at=STAMP,
            opener=unexpected, delay=0, project_root=tmp_path, http_cache=tmp_path / "cache",
        )
    assert not list((tmp_path / "out").glob("*.zip"))
