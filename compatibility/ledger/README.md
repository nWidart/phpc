# Compatibility ledger and shard queue

Build a local snapshot for **one PHP release, compiler build and SDK runtime**.
The ledger reads a local Git tag and existing private reports. It never invokes
PHP, runs a PHPT section, downloads tests or publishes anything. A claim assigns
review work. It gives no permission to run the cases.

## Generate the report

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Follow the [census guide](../census/README.md) to verify the inventory, build
provenance and runtime. Keep driver reports, provenance and any error logs
private. Use a previously verified census result as the trust record.
Independently verify the SDK fingerprint before accepting it. Copying an
untrusted input's identity into the trust record defeats this check.

Set `repo` to the local php-src repository and `private` to the directory with
the two reviewed reports. This example uses a trusted census result and its
[external provenance](../census/README.md#reports-with-a-null-compiler-revision).
Omit `--provenance` when the reports contain the verified compiler revision.

~~~sh
umask 077
ledger=compatibility/ledger
mkdir -p "$ledger/output"
python3 -B "$ledger/ledger.py" 8.4.29 "$repo" \
    --trust "$private/census-verification/result.json" \
    --provenance "$private/census-verification/provenance.json" \
    --report upstream "$private/upstream.json" \
    --report stdlib "$private/stdlib.json" \
    --claim reviewed compatibility/upstream/php-8.4.29.sha256 \
    --claim reviewed compatibility/stdlib/upstream.sha256 \
    --html > "$ledger/output/php-8.4.29.html"
~~~

Open the HTML file offline. It has no scripts or external resources. Omit
`--html` and redirect to a JSON file for the `phpc-ledger-v1` projection.
Keep generated files in the ignored `output/` directory. Exit 0 means the
snapshot is valid and ownership is disjoint. Exit 1 emits the report with
ownership conflicts. Invalid evidence or claims exit 2 without a report.

## What counts

The census importer verifies the tagged commit, frozen manifest, path digests,
complete reviewed selections and driver invariants. The ledger requires the
trusted `version`, `commit`, `profile`, `compiler_revision`, `phpc_sha256`, `sdk`
and `sdk_fingerprint` to match. The fingerprint covers the complete SDK and
stock runtime. Only the census's `sdk-full` profile is supported. Use separate
reports for Linux and macOS, PHP 8.4.29 and 8.3.38, or different builds.
Host baselines are rejected.

The trust record supplies identity only. All counts come from newly validated
per-path evidence. Aggregate summaries alone cannot earn credit. The ledger
cross-checks strict totals with the fresh census. Its projection retains
release paths and verdict categories, omitting raw diagnostics, local file
locations, driver output and provenance text.

| View | Meaning |
| --- | --- |
| Verified | Strict matches over every pinned path in the group. A release always has 21,720 paths for 8.4.29 or 19,745 for 8.3.38. |
| Executed | Confirmed completed comparisons, including differences and expectation-only results. Upstream XFAILs and unseeded diagnostics are excluded. |
| Agreement | Strict matches over completed comparisons. A dash means no comparisons. |
| Upstream XFAIL | A reviewed upstream XFAIL. Stock missed the PHPT expectation, so a matching mode earns no credit in any view. |
| Unseeded diagnostic | A reviewed PHPT that prints an unseeded value. Stock and every mode met the expectation, but a match is chance, so no view gives credit. |
| Compile match | A matching VM pack diagnostic. No VM execution credit. |
| Skipped, unsupported, runner error | Separate counts for skip decisions, unmet requirements and failures to establish a comparison. |
| Unknown | Pinned paths absent from this snapshot. |

The strict row requires agreement across run, VM execution and the linked
program on the same path. Mode rows describe each target independently. Never
sum them. A passed mode retains its own credit if another mode fails. For
combined harness failures, failed modes stay in runner errors when the census
cannot establish completion. A recorded matching VM diagnostic stays visible
in the VM view. Native execution requires separate evidence.

Each invocation **replaces the full snapshot**. Supply the current report
for each selection, replacing earlier files on reruns. The ledger has no
history, timestamps or pass cache. The operator chooses the current inputs.
A failing rerun removes credit. Dropping a selection leaves its unique paths
unknown. Dropping a case within a selection invalidates the report. An exact
repeat is idempotent. Overlapping selections must agree on every shared row.
Conflicting copies invalidate the snapshot. Refresh any bound provenance for changed
reports. Never reuse a previous result after an invalid import.

## Assign review work

Each optional `--claim OWNER MANIFEST` reads one or more lines of lowercase
SHA-256, two spaces and the exact release path. Use short public owner names
with letters, digits, dots, underscores or hyphens, starting with a letter
or digit. Claim any subset of the pinned release. For a whole shard, use the
[census inventory command](../census/README.md#verify-the-inventory) with
`--shard`. Claims never admit new evidence selections.

The example assigns both reviewed manifests to one owner because they share
eight paths. Repeated claims by one owner count once. Distinct owners on the
same path appear in `conflicts` and a separate `(conflict)` group. Neither
owner receives that path. The queue partitions each frozen shard into
`assigned`, `conflicts` and `unclaimed`. Ownership and test status are independent.
A measured path can still be unclaimed.

Run the synthetic tests without PHP or a php-src checkout.

~~~sh
python3 -B -m unittest discover -s compatibility/ledger -v
~~~
