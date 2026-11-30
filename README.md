# InfinityDB symbol tools

Independent tooling for Infinity SVG acquisition, reviewed overrides,
font resolution/text conversion, duplicate detection and compression.
InfinityDB retains authoritative source selection and browser publication.
This repository contains no third-party SVGs, logos, font files or raw
Army data. The MIT code license does not grant rights over acquired assets.

## Current scope

The package validates the `InfinityDB raw symbol acquisition requests`
v1 format without network access by default. An explicit `--acquire` run
fetches the specified **raw** upstream SVG bytes, retains the existing
deterministic `SYMBOLS ...zip` format and writes version-3 snapshot
provenance bound to the supplied Army ZIP. It also records fetched and
HTTP-404-unavailable URLs in a separate `.raw-report.json` report.
It does not modify InfinityDB.

The application repository remains authoritative for which Army, legacy
and static declarations contribute URLs, source/reference identities,
browser-facing symbol mappings, static asset placement and release packaging.
This repository owns reviewed SVG overrides, upstream identity propagation,
font substitution/text-to-path processing, duplicate detection and render-
validated compression. InfinityDB's external-producer cutover is complete;
every new candidate still needs independent consumer verification and review.

## Full pipeline

Select the exact Army ZIP and matching v3 manifest, exported source and
override lookup plans, and reviewed override directory once:

```powershell
python -m infinity_symbol_tools.pipeline --source-plan source-plan.json --override-lookups override-lookups.json --army "JSON example.zip" --army-manifest "JSON example.json" --overrides local/image_overrides --output local/work/symbols/example-run --acquire
```

For an offline run, replace `--acquire` with `--raw-archive "SYMBOLS example.zip"`
(the matching `.json` and `.raw-report.json` must be alongside it). Use an
existing override directory, empty if appropriate. The installed command
`infinity-symbol-pipeline` and workspace adapter `python -m tools.run_pipeline`
accept the same options. The runner invokes the existing seven stages.
Defaults: resvg, inkscape-shell, 512-pixel duplicate rendering, two jobs
and balanced compression. See `--help` for supported settings.

Each run uses a new output directory. Completed stages retain immutable
file inventories and completion records linked to the original inputs,
settings and earlier stage records. Failed/interrupted attempts remain
under `attempts/`. Resume without repeating the original arguments:

```powershell
python -m infinity_symbol_tools.pipeline --output local/work/symbols/example-run --resume
```

Resume verifies the selected source, override and alias bytes and completed
stage inventories; only unfinished stages are retried. Changed inputs or
settings require a new run. Acquisition can be retried only when originally
selected. Installed font and tool evidence remains in the stage receipts.
Do not run two producers against the same output directory.

For independent new runs, explicitly select shared local processing caches:

```powershell
python -m tools.run_pipeline --source-plan source-plan.json --override-lookups override-lookups.json --army "JSON example.zip" --army-manifest "JSON example.json" --overrides local/image_overrides --output local/work/symbols/example-run --raw-archive "SYMBOLS example.zip" --compression-cache local/cache/symbols/compression --duplicate-cache local/cache/symbols/duplicates
```

The compression cache is disposable and local to a trusted toolchain. Only successful,
self-contained text-free SVG compression results using resvg are reused.
Keys bind the canonical member path and bytes, processor source, tool versions
and executable hashes, Python/Pillow and compression parameters. External
dependencies, changed inputs and failed or corrupted entries are processed
normally. The duplicate-render cache reuses decoded RGBA hashes of successful
self-contained, text-free resvg renders, keyed by effective SVG bytes, renderer
and processor identity and render width. Font-dependent or external-dependent
SVGs are rendered normally. Duplicate grouping and representative selection
always use the entire incoming source and current font classifications.
Each run produces complete new reports and archives; the existing consumer
receipt schema is unchanged. Compression diagnostics are in the compression
run report; duplicate reuse diagnostics are in the local
`deduplication/duplicate-state.cache.json` pinned by the completion record.
Resume retains the original cache selections. Omitting a cache option disables
that stage's reuse. InfinityDB's unified source preparation enables duplicate
and compression reuse for new symbol runs; the standalone producer remains
explicitly opt-in. Full November corpus acceptance (1,102 effective SVGs,
808 canonical assets) reproduced the retained canonical and compressed ZIPs,
substantive reports and independent publication manifest. The cold/warm
pipeline took 390.74/118.13 s, reusing 690 of 808 duplicate renders and
797 of 808 compression results in the warm run. Compression alone took
281.03/20.50 s. The independent publication candidates had identical manifest
SHA-256 `af9b0a927a8531263f083a12ef24b480eadb5b47967cd89c693b9987a32d4339`.

Optional `--conversion-cache local/cache/symbols/conversion` reuses successful
self-contained text conversions on Windows. It fingerprints the discovered
installed font bytes, selected alias configuration and converter identity.
Diagnostics are retained in `conversion/text-conversion-state.cache.json`.
Leave this cache disabled for ordinary updates on the tested workstation:
the full font fingerprint costs more than converting its 107 canonical text
assets. The November 30 reference/cold/warm runs took 59.73/98.72/75.37 s
respectively, despite complete warm reuse and byte-identical canonical ZIPs.

For explicit network acquisition, add `--http-cache local/cache/symbols/raw-http`
with `--acquire`. A valid strong ETag and verified local SVG are required for
reuse after an HTTP 304; ambiguous responses retry without a validator.
Missing assets are always requested again. The raw report's `network` method
covers downloaded and network-revalidated SVG bytes; the companion
`*.http-cache.json` records individual HTTP outcomes and transferred SVG bytes,
and the pipeline pins it in the raw stage completion record. The raw ZIP and
consumer receipt format remain unchanged. Every URL is still requested; the
existing request delay remains in force. CDN revalidation does not prove origin
freshness. Omitting the option performs ordinary acquisition.

For a bounded live probe against a retained run, use
`python -m tools.probe_http_validators --retained-run local/work/symbols/example-run --output local/work/http-probe/validators.json`.
Add `--acquisition-check` with a new output path to compare cold and warm
acquisition ZIPs using a small sample. On November 30, nine available SVGs
supported strong ETag revalidation and one missing SVG remained HTTP 404.
The cold/warm sample transferred 1,050,745/0 SVG body bytes and produced
byte-identical raw ZIPs. Full live acquisition was not repeated.

A successful run emits `handoff/inputs.json` with local absolute paths in
InfinityDB's existing promotion-input format, plus the expected reports and
processed files. Raw and effective archives remain in their stage directories.
The handoff does not approve artwork or publish anything. InfinityDB must
independently verify, prepare, review and promote the candidate using its
[data lifecycle](https://github.com/frankysan/InfinityDB/blob/main/data/README.md#symbol-build-lifecycle).
For another machine, explicitly select transferred paths.

## Source handoff

Run from an InfinityDB checkout, providing one existing Army ZIP with its
matching source provenance manifest:

```powershell
.\.venv\Scripts\python.exe -m tools.symbols.export_symbol_source_plan --snapshot "data/raw/JSON example.zip" --manifest "data/manifests/snapshots/JSON example.json" --output local/symbol-source-plan.json
```

Copy the read-only plan and the **same** Army ZIP to the source-tool
machine. Then, in this project's installed environment:

```powershell
infinity-symbol-source --plan symbol-source-plan.json --army "JSON example.zip"
```

This verifies the exact `inputArtifact` basename and byte SHA-256, schema,
lowercase hash, one approved HTTPS host/path, deterministic URL ordering,
unique archive paths and portable relative `.svg` destinations. Without
`--acquire`, it performs **no HTTP requests**.

To explicitly acquire and archive raw SVGs:

```powershell
infinity-symbol-source --plan symbol-source-plan.json --army "JSON example.zip" --acquire --destination data/raw/symbols --manifest-dir data/manifests/snapshots
```

Acquisition prints an initial request count, progress after the first request,
then every 25 requests and at the end of retrieval, including downloaded and
HTTP-404 counts. The final artifact summary follows validation and publication.
Acquisition validates returned XML without altering the source bytes. Only
HTTP 404 is recorded as unavailable; other HTTP errors, invalid SVGs and
unexpected redirects fail without publishing a new ZIP/manifest. Existing
archives are never overwritten. Snapshot provenance publication uses
exclusive same-directory `.json.tmp` staging and no-replace hard-link
creation: an existing v3 JSON is reusable only with identical canonical
bytes. Different provenance, symlink destinations or occupied staging fail
without replacing earlier evidence; inspect interrupted staging before
cleanup. This requires a filesystem supporting hard links and does not
change raw/effective ZIP or stage-receipt publication rules. The companion
`.raw-report.json` identifies source URLs, hashes and unavailable assets,
but is not processed artwork; it must pass through the remaining stages.

Raw acquisition and effective processing require a newly created provenance
manifest, including when a competing run publishes identical bytes. Rollback
therefore cannot delete another run's manifest. Direct `write_snapshot_manifest`
calls remain idempotent by default, using exact UTF-8 bytes; CRLF and LF differ.
The optional producer-relative `snapshot.archive.path` is informational.
Consumers explicitly select a transferred archive and verify its hashes without
rewriting provenance or resolving the producer's path on the receiving host.

A v1 plan contains `format`, `formatVersion`, `inputArtifact`
(`name`, `sha256`), `sourceDocumentCount` and sorted `requests`
(`url`, `archivePath`). URL meaning and request authority come from
InfinityDB's existing, reviewed source discovery; the validator does not
infer gameplay identities or invent aliases.

## SVG processing components

The original `svg_processor` and `svg_compress` implementations have
been copied here with their source-facing test fixtures. Reviewed SVG
font aliases are packaged as `font-aliases.json`; no font files are bundled.
Their existing CLI entrypoints are now `infinity-symbol-fonts` and
`infinity-symbol-compress`.

The standalone `override_processing.resolve_reviewed_overrides` engine
handles reviewed direct overrides, category-scoped propagation when
original upstream SHA-256 identities match, conflicts, and unused
overrides. It takes a separately reviewed URL-to-*override* lookup
path mapping; **override paths are not raw ZIP archive paths**.

The new `infinity-symbol-overrides` command accepts that pinned
lookup plan, the original Army ZIP and raw ZIP/provenance/report, and
locally reviewed override SVGs. It validates every raw source outcome
and produces an immutable `EFFECTIVE-SYMBOLS ...zip`, v3 provenance
and a version-1 `.effective-report.json` that records:

- Exact input plan/lookup/raw report, raw ZIP and Army hashes.
- Original upstream hashes (including missing raw sources), direct
  and propagated override identities and effective output hashes.
- Unused override paths, raw 404s and effective unavailability.
- `overrides: completed` with font audit, deduplication, text
  conversion and compression **all pending**.

To generate the lookup plan, use the InfinityDB checkout:

```powershell
.\.venv\Scripts\python.exe -m tools.symbols.export_symbol_override_lookups --snapshot "data/raw/JSON example.zip" --manifest "data/manifests/snapshots/JSON example.json" --source-plan local/symbol-source-plan.json --output local/symbol-override-lookups.json
```

Then process the raw source in this repository:

```powershell
infinity-symbol-overrides --source-plan symbol-source-plan.json --override-lookups symbol-override-lookups.json --army "JSON example.zip" --raw-archive "SYMBOLS example.zip" --raw-manifest "SYMBOLS example.json" --raw-report "SYMBOLS example.raw-report.json" --overrides local/image_overrides --destination data/effective --manifest-dir data/manifests/snapshots
```

These are **intermediate research/build artifacts**, not ready-to-publish
browser symbols. No font files or override images are redistributed.

The read-only audit stages are `infinity-symbol-preflight` and
`infinity-symbol-font-audit`.

The first stage is `infinity-symbol-preflight`. It verifies
the complete effective ZIP against its v3 provenance and intermediate
report, then produces `svg-preflight.json` with the same structural
parse/text/font-declaration fields and counters as InfinityDB's existing
SVG preflight. A separate stage receipt pins the report and effective
archive SHA-256; it records `passed` or `failed`. The stage reads but
does **not** modify the override artifact or mark font resolution,
deduplication, conversion or compression as complete.

```powershell
infinity-symbol-preflight --effective-archive "EFFECTIVE-SYMBOLS example.zip" --effective-manifest "EFFECTIVE-SYMBOLS example.json" --effective-report "EFFECTIVE-SYMBOLS example.effective-report.json" --output data/reports/svg-preflight.json --receipt data/reports/svg-preflight-state.json
```

After a passed structural preflight, `infinity-symbol-font-audit`
resolves used font references using the installed font index and the
reviewed alias configuration. It preserves InfinityDB's established
font-audit report fields and emits a second receipt pinned to both
preflight files, the alias configuration and hashes of the **actual
installed font files** used for resolution. No font binaries or
absolute font paths appear in either report.

```powershell
infinity-symbol-font-audit --effective-archive "EFFECTIVE-SYMBOLS example.zip" --effective-manifest "EFFECTIVE-SYMBOLS example.json" --effective-report "EFFECTIVE-SYMBOLS example.effective-report.json" --preflight-report data/reports/svg-preflight.json --preflight-receipt data/reports/svg-preflight-state.json --output data/reports/font-audit.json --receipt data/reports/font-audit-state.json
```

Unresolved or ambiguous effective font references produce a failed
receipt and a reproducible diagnostic report; later processing stages
must not consume that failed audit.

The next optional stage is `infinity-symbol-duplicates`. It consumes the
unchanged effective ZIP and a **passed, hash-pinned font-audit receipt**,
verifies every SVG member and classification, and runs the ported exact-
and visual-duplicate detector. It emits the existing three CSV reports,
a stable canonical URL/path mapping and a separate stage receipt that
pins each CSV SHA-256, renderer/version, render size and font-audit
evidence. It never modifies the source ZIP.

```powershell
infinity-symbol-duplicates --effective-archive "EFFECTIVE-SYMBOLS example.zip" --effective-manifest "EFFECTIVE-SYMBOLS example.json" --effective-report "EFFECTIVE-SYMBOLS example.effective-report.json" --font-report data/reports/font-audit.json --font-receipt data/reports/font-audit-state.json --reports-directory data/reports/duplicates --receipt data/reports/duplicate-state.json --render-size 512 --renderer resvg --jobs 4
```

The renderer (default: `resvg`) and its runtime dependencies must
be installed separately. The exact-byte detector remains usable as
fallback evidence if rendering fails, but a nonzero visual-render
error count produces a **failed** receipt rather than a completed
deduplication claim. CSV summary timing can vary between runs; its
exact produced bytes are pinned in the receipt.

The next independent stage is `infinity-symbol-text-conversion`.
It requires the **passed duplicate-stage receipt and its three CSV
reports**, plus the pinned font audit and original effective ZIP.
It verifies the canonical mapping against the source hashes and CSV
rows, rechecks font aliases, font resolution and installed font-file
hashes, then runs the original text converter **only for canonical
text-bearing representatives**. Canonical SVGs with no active text
are retained unchanged; redundant source identities remain in the
mapping, not in the intermediate output ZIP.

```powershell
infinity-symbol-text-conversion --effective-archive "EFFECTIVE-SYMBOLS example.zip" --effective-manifest "EFFECTIVE-SYMBOLS example.json" --effective-report "EFFECTIVE-SYMBOLS example.effective-report.json" --font-report data/reports/font-audit.json --font-receipt data/reports/font-audit-state.json --duplicate-receipt data/reports/duplicate-state.json --duplicate-groups data/reports/duplicates/duplicate-groups.csv --duplicate-errors data/reports/duplicates/duplicate-render-errors.csv --duplicate-summary data/reports/duplicates/duplicate-summary.csv --output-archive data/intermediate/CANONICAL.zip --conversion-report data/reports/svg-text-to-path-report.csv --conversion-summary data/reports/text-conversion-summary.csv --receipt data/reports/text-conversion-state.json --converter inkscape-shell --jobs 2
```

The result is a deterministic intermediate canonical ZIP (not a
publication artifact), the existing two conversion CSVs, and a stage
receipt pinned to the source, font evidence, duplicate evidence,
converter/version and per-member output SHA-256. Conversion errors
or remaining active text yield a failed receipt and diagnostics but
**no output ZIP**. No previous report or artifact is overwritten.
Final visual fidelity and compression remain pending.

Install optional Python processing dependencies separately:

```powershell
python -m pip install -e ".[test,processing]"
python -m pytest -q
```

Actual font conversion/compression additionally requires the selected
external tools, including Inkscape or resvg and (for compression) SVGO.
Their versions and rendering tolerances must be pinned in processing
provenance before output can replace an InfinityDB artifact. The full
pipeline runner invokes these stages without changing their receipt formats.

## Canonical render-validated compression

`infinity-symbol-canonical-compression` accepts the canonical-only
text-conversion ZIP and its passed, SHA-256-pinned receipt. It verifies
every ZIP member and source hash, rejects remaining active SVG text,
then invokes the existing display-aware compressor using a **balanced**
(default) or **small** raster-validated profile. Both resvg and
Inkscape are supported as explicitly selected renderers. The selected
renderer and SVGO versions, target sizes, DPRs and tolerance settings
are recorded in a new `compression` stage receipt.

```powershell
infinity-symbol-canonical-compression --canonical-archive data/intermediate/CANONICAL.zip --conversion-receipt data/reports/text-conversion-state.json --output-archive data/intermediate/COMPRESSED.zip --receipt data/reports/compression-state.json --report data/reports/compression-report.csv --candidates-report data/reports/compression-candidates.csv --run-report data/reports/compression-run.json --profile balanced --renderer resvg --jobs 2
```

The compressed ZIP retains the canonical relative paths, with a
per-member SHA-256 mapping to the text-converted source. All three
original compressor reports are pinned. Missing output members,
unresolved render/SVGO errors, missing tool versions, or a mismatch
in the input receipt abort the stage without publishing an output.
The original canonical ZIP is not modified. This remains an
**intermediate**, not an accepted browser publication artifact:
production rendering parity and an InfinityDB-side final verifier
are still required.

## Development

Python 3.11 or newer; acquisition and read-only validation use only the
standard library at runtime.

```powershell
python -m pip install -e ".[test]"
python -m pytest -q
```

All tests run offline using simulated HTTP responses. GitHub Actions checks
the installed package on Windows, Ubuntu and macOS. No other repository is
needed to install or test acquisition or the lightweight processing fixtures.

## Consumer boundary

InfinityDB verifies/imports the final processed artifact and publishes
semantic browser paths without recompressing it. SVG font substitution is
separate from InfinityDB's browser font packaging. Normal builds, serving
and Docker remain offline and independent of this repository.
