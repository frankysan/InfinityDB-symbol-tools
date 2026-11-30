"""Bounded read-only HTTP validator probe using a previously pinned source plan."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from infinity_symbol_tools.effective_processing import read_pinned_raw_source
from infinity_symbol_tools.raw_acquisition import _checked_svg, acquire_raw_symbols
from infinity_symbol_tools.source_plan import load_source_plan, sha256_file


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retained-run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--acquisition-check", action="store_true")
    args = parser.parse_args()
    pins = json.loads((args.retained_run / "run.json").read_text(encoding="utf-8"))["files"]
    paths = {}
    for name in ("source_plan", "army", "raw_report"):
        path = Path(pins[name]["path"])
        if sha256_file(path) != pins[name]["sha256"]:
            raise ValueError(f"Retained {name} changed")
        paths[name] = path
    plan = load_source_plan(paths["source_plan"], army_archive=paths["army"])
    prior = json.loads(paths["raw_report"].read_text(encoding="utf-8"))
    old = {row["url"]: row["sha256"] for row in prior["assets"]}
    missing = {row["url"] for row in prior["unavailableAssets"]}
    groups = defaultdict(list)
    for row in plan["requests"]:
        if row["url"] in old:
            groups[row["archivePath"].split("/")[0]].append(row)
    selected = []
    for group in sorted(groups):
        rows = groups[group]
        selected.extend(rows[i] for i in sorted({0, len(rows) // 2, len(rows) - 1}))
    selected.extend(row for row in plan["requests"] if row["url"] in missing)
    opener = build_opener(NoRedirect())
    if args.acquisition_check:
        sample = {**plan, "requests": sorted(selected, key=lambda row: row["url"])}
        root = args.output.parent
        cache = root / "raw-cache"
        outcomes = []
        results = []
        for label in ("cold", "warm"):
            start = time.perf_counter()
            directory = root / label
            result = acquire_raw_symbols(
                sample, paths["army"], directory, directory,
                opener=opener.open, delay=0.2, project_root=root, http_cache=cache,
            )
            verified = read_pinned_raw_source(
                sample, paths["army"], result.archive, result.snapshot_manifest, result.report,
            )
            outcomes.append(verified)
            diagnostics = json.loads(result.archive.with_suffix(".http-cache.json").read_text())
            metrics = {key: diagnostics[key] for key in (
                "requests", "httpRequests", "downloaded", "revalidated", "unavailable", "svgBodyBytes",
            )}
            results.append({"run": label, **metrics, "seconds": round(time.perf_counter() - start, 3),
                            "archiveSha256": sha256_file(result.archive)})
            print(json.dumps(results[-1]), flush=True)
        assert outcomes[0] == outcomes[1]
        assert results[0]["archiveSha256"] == results[1]["archiveSha256"]
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump({"results": results, "byteParity": True}, stream, indent=2)
        return
    results = []
    def request(url, **conditional):
        start = time.perf_counter()
        headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache", **conditional}
        try:
            response = opener.open(Request(url, headers=headers), timeout=20)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            body = response.read()
            if response.geturl() != url:
                raise ValueError("Unexpected redirected URL")
            if status == 200:
                _checked_svg(body, url=url)
            result = {
                "status": status, "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest() if status == 200 else None,
                "seconds": round(time.perf_counter() - start, 4),
                "headers": {name: response.headers.get(name) for name in (
                    "ETag", "Last-Modified", "Date", "Age", "Cache-Control",
                    "Server", "Via", "Vary", "Content-Encoding", "Content-Length",
                )},
            }
        time.sleep(0.2)
        return result
    for row in selected:
        url = row["url"]
        first = request(url)
        observed = {"request": row, "priorSha256": old.get(url), "initial": first}
        if first["status"] == 200:
            etag, modified = (first["headers"][name] for name in ("ETag", "Last-Modified"))
            if etag:
                observed["etagMatch"] = request(url, **{"If-None-Match": etag})
                observed["etagMismatch"] = request(url, **{"If-None-Match": '"infinitydb-probe-mismatch"'})
            if modified:
                observed["modifiedMatch"] = request(url, **{"If-Modified-Since": modified})
            if etag and modified:
                observed["precedence"] = request(url, **{
                    "If-None-Match": '"infinitydb-probe-mismatch"', "If-Modified-Since": modified,
                })
            observed["repeat"] = request(url)
        results.append(observed)
        print(json.dumps(observed), flush=True)
        if first["status"] not in {200, 404}:
            break
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({
            "observedAt": datetime.now().astimezone().isoformat(),
            "planSha256": pins["source_plan"]["sha256"], "rawReportSha256": pins["raw_report"]["sha256"],
            "results": results,
        }, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
