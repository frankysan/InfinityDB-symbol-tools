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

## Authenticated MCP development

When using MCP, verify the checkout, call `gateway_capabilities()`, and
inspect the discovered schemas before choosing a route. Discovery and a
matching on-disk source identity do not establish execution acceptance.

Use the existing tracked adapter for offline checks:
`start_script_job(repository="InfinityDB-symbol-tools", module="tools.run_checks")`.
For focused work, supply one to eight distinct whole test files in `args`,
for example `["tests/test_source_plan.py", "tests/test_raw_acquisition.py"]`.
The equivalent standalone command is
`python -m tools.run_checks tests/test_source_plan.py tests/test_raw_acquisition.py`.
Omit targets for the full suite. Prefer one focused invocation when process
isolation is unnecessary; retain the full offline suite for broad acceptance.

Poll the returned job ID, advancing the byte cursor when output remains.
Inspect terminal status, exit code and the pytest footer; recover original
output with `output_mode="raw"` rather than rerunning. As of 2026-12-02,
authenticated generic development pytest and both single/batch
`start_test_job` routes reject this repository (AI-0001). The adapter
does not yet return structured test outcomes or support bounded test-job waits;
do not assume these features apply to arbitrary tracked scripts. Recheck
the generic route after a relevant gateway update, not on every run.

A local authenticated comparison on 2026-12-02 selected the same 40 source
plan/raw acquisition tests: one combined job passed all 40 (1.11 s job,
0.52 s pytest), versus 22 + 18 passing in separate jobs (2.46 s combined
job time, 0.93 s pytest). One launch and one terminal read suffice for
the combined job; separate jobs needed two of each. This is a small,
sequential fixture workload, not an end-to-end agent-time benchmark; cache
and tool transport variation were uncontrolled.

For a retained artifact handoff, prefer `verify_workspace_files` for batches
of explicitly selected paths, with expected hashes from the stage receipts
where available. Retry only failed/incomplete rows; verification of file
bytes does not replace producer or consumer semantic validation. Use
`list_workspace_zip_members` or targeted member reads for archive research
rather than transferring complete archives. Native image inspection is
limited to supported raster formats (not SVG); use a deliberately rendered
PNG for visual review. Pin exact source hashes for original image delivery
and distinguish derived previews from exact bytes. Keep render fidelity
checks in the producer's selected toolchain.

On 2026-12-02, a single authenticated verification of the retained November
30 warm integration run matched all 12 receipt-pinned files (five compression
outputs, six earlier stage completion records, and the run descriptor).
It hashed 4,428,677 bytes and returned 1,776 characters of result JSON in
6.66 s observed tool-call time. Build the batch directly from the receipt
instead of manually transcribing hashes. This verifies the listed bytes,
not the full recursive receipt graph or renewed consumer acceptance.

Structured object arguments are available for local tracked scripts that
already accept JSON; this producer's existing CLI takes string arguments,
so no new serialization layer is needed. SQLite and managed application
previews are not needed for this standalone ZIP/SVG producer. Consumer
browser acceptance and any commit-pinned remote integration remain separate
and require the appropriate authorization and exact receiving revision.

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
