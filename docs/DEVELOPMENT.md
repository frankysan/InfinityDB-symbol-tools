# Development and integration

This guide owns the standalone graphical-producer workflow. See
[README.md](../README.md) for actual stage CLI contracts and current
cutover status, [pyproject.toml](../pyproject.toml) for dependencies,
[GitHub Actions](../.github/workflows/tests.yml) for hosted tests, and
[CHANGELOG.md](../CHANGELOG.md) for meaningful operator outcomes.
[AGENTS.md](../AGENTS.md) is the agent entry point.

## Boundary between producer and application

InfinityDB selects and exports authoritative Army-bound raw-source URLs
and reviewed override lookup identities. This repository validates the
pinned source/lookup plans and processes **raw graphical bytes**. It owns
retrieval, reviewed overrides, font audit/text-to-path conversion, exact
and visual deduplication, and render-validated SVG compression. InfinityDB
owns semantic identity resolution, published browser paths, application
verification, final tracked symbol inventory and release packaging.

Do not infer Unit/Peripheral identity from filenames, perform application
publication here, or let an intermediate ZIP masquerade as a processed,
accepted symbol publication. The external producer cutover is complete;
the application independently verifies each new candidate. Use the full
pipeline for routine updates and the individual stages for diagnostics.

## Stage invariants

- A v1 raw source plan binds requests and sorted portable archive paths
  to an exact Army ZIP basename/SHA-256. Reject unexpected URL hosts,
  malformed paths, altered input ZIPs or ambiguous source requests.
- Raw acquisition is opt-in with `--acquire`; validation without that
  flag must not perform HTTP. Preserve original SVG bytes and report
  fetched versus 404-unavailable URLs separately. Failed HTTP, invalid
  SVGs and mismatched provenance do not publish a complete source ZIP.
- Reviewed override lookup paths are **not** raw ZIP member names.
  Direct override, identical-*upstream*-hash propagation, conflicts,
  unavailable originals and effective output hashes are distinct
  evidence. Never propagate from matching names or already-overridden
  bytes; never drop a conflict silently.
- Keep raw, effective, canonical text-converted and compressed ZIPs
  separate. Every downstream stage verifies its upstream archives,
  reports and passed SHA-256-pinned receipts; no stale/failed receipt
  may authorize a later stage.
- Use the explicitly selected installed fonts, font-alias configuration,
  renderer, text converter and SVGO versions. Report unresolved fonts,
  rendering errors and visual fidelity checks as failures; never assume
  portable output without checking renderer/toolchain differences.
- Cross-run compression and duplicate-render reuse is opt-in. Treat caches as disposable local
  working evidence, not a portable authority or a substitute for stage receipts.
  Cache only successful self-contained text-free resvg results; pin input bytes,
  processor and toolchain identities and validation parameters. Reconstitute
  complete reports and outputs and verify the current handoff normally. For
  duplicate rendering, cache only RGBA hashes of eligible source bytes; always
  regroup the complete incoming set using current classifications. Keep local
  cache diagnostics separate from the strict consumer duplicate receipt.
- Text-conversion reuse remains explicitly opt-in. Bind it to the discovered
  installed font bytes, alias policy and converter environment; do not enable
  it by default where fingerprinting outweighs conversion. Audit and
  normalization must use the same selected font aliases. Exclude legacy `.fon`
  bitmap files from font discovery, including registry results.
- Optional raw HTTP reuse requires a strong ETag for the exact URL, a valid
  locally verified SVG, and a matching current HTTP 304. Do not cache missing
  assets or rely on timestamps, Army revisions or URL stability alone. Retain
  per-request revalidation diagnostics separately from the raw handoff schema.
  Keep ordinary retrieval available; CDN behavior is not an origin-freshness
  guarantee.
- No stage edits the original Army snapshot, source ZIP, override input
  or InfinityDB checkout. New outputs should refuse overwriting earlier
  evidence. Record exact source/processed byte hashes and stage status.

## Development and acceptance

Python 3.11+; source validation is standard-library-only at runtime.
Graphical processing uses the optional Python dependencies and selected
external binaries. For the repository's broad offline suite, use:

```powershell
python -m pip install -e ".[test,processing]"
python -m pip check
python -m pytest -q
```

CI installs these extras and runs pytest on Ubuntu, Windows and macOS
with Python 3.11. Tests use simulated HTTP/fixtures and do not require
live Army data or a sibling checkout. The test matrix does **not**
establish that installed external Inkscape/resvg/SVGO versions pass a
complete production image-fidelity run; that is a separate, explicitly
pinned integration check.

When changing an external stage output, verify: plan/source/Army hash
parity; producer and consumer schema/version; correct negative cases;
required external tool versions; representative real SVG rendered
fidelity; and InfinityDB's importing verifier on the exact receiving
revision. Keep existing processed-result contracts available until a
reviewed cutover. Source-tool completion does not by itself authorize
runtime/browser publication.

## Files, documents and retirement

New ignored source/override originals and working outputs belong in
purpose-specific `local/data/symbols/`, `local/research/symbols/`,
`local/validation/symbols/`, `local/handoffs/symbols/` or
`local/work/symbols/`, with source SHA/run ID in the path.
`local/image_overrides/` is the active ignored, reviewed-override source and
Windows Syncthing Send Only folder for the Linux receiver
`~/syncthing/infinitydb/image-overrides/`. Its folder ID and receiver location
were preserved when the sender moved from the main InfinityDB checkout.
Other documented `data/` command examples are compatibility paths,
**not** permission for a blind migration.
Do not commit upstream SVGs, downloaded fonts, raw Army data or
private override files. The MIT code license does not cover their
copyrights; any processed-asset publication requires the relevant
rights and the consumer's review.

Update README for CLI/stage changes, this guide for development
conventions, tests for stage guarantees, and changelog only for
meaningful operator changes. Record actionable code, tooling, workflow and
instruction improvements in the [agent improvement log](AGENT_IMPROVEMENTS.md),
following the required behavior and entry format there. Recording a suggestion
does not authorize implementation or expand the current task.
Keep the log limited to unresolved work: remove completed entries after required
validation, preserving durable guidance in its owning documentation. Retire
declined or superseded entries after recording the decision; Git history
provides the historical record without a separate completed-items archive.

For a bounded audit, helper, conversion
experiment or report, identify its reason, input revision, consumers,
permanent findings and retirement trigger at creation. When fulfilled,
retain useful accepted provenance or the reusable code, and retire
obsolete wrappers/reports/tests together instead of an automatic
`archive/` copy. Protect ignored/unique inputs with verified backups
before any deletion.

Cross-repo delivery records source and Army ZIP SHA-256, plan/lookup
versions, every required stage receipt, toolchain, producer commit,
consumer commit and actual acceptance result. Never automatically
synchronize or modify another repository.
