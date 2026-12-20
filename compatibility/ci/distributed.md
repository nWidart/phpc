# Distributed PHP release census

Call the [reusable workflow](../../.github/workflows/census-parallel.yml)
with no inputs or secrets and `contents: read`. It runs every selection in
[registration order](../census/evidence.py) for reporting purposes. Execution
order depends on measured cost. The single-host [reproduction](README.md#reproduce-the-release-census)
uses the same driver, controls and public JSON contract.

## Build and isolation

Build once on Linux arm64 from a Git archive of the checked-out revision.
The [Dockerfile](../../experiments/embedded/linux.Dockerfile) builds Rust
and PHP in independent stages. The SDK depends on the pinned Debian base,
system packages, build script with its exact PHP commit, configure script,
load patch and makefile. Compiler changes leave these layers reusable. The
`census` target copies the installed SDK and release compiler into the tools
image. The default target also supplies the PHP source tree for manual x86-64
checks. A cold build installs packages from the live Debian repositories.
Compare fingerprints before combining evidence from different builds.

For another arm64 job, use Buildx with the same archived context, Dockerfile,
`target: census`, `load: true` and
`cache-from: type=gha,scope=phpc-embedded-arm64-v1`. Only scheduled and
manually dispatched runs on `refs/heads/main` export the intermediate layers
with `mode=max` and save successful timing history. GitHub scopes caches by
ref. Trusted main runs cannot restore pull request merge-ref caches. No
worker uploads a cache. No registry credentials or write permissions are
required. Do not run this workflow under `pull_request_target`.

The builder probes the SDK and compiler, saves one compressed Docker archive
and passes its SHA-256, image ID, compiler hash, SDK fingerprint, revision
and assignments through job outputs. Workers verify the archive before loading
and the tagged image ID before running. Each runner independently verifies the
PHP tag, frozen inventory, reviewed manifests and staged PHPT bytes. The
[existing runner](reviewed.py) starts one unprivileged container per selection
without networking, capabilities or privilege escalation. The filesystem and
staged cases are read-only. Each container has a private 1 GiB executable
temporary filesystem. No token, checkout or Docker socket is mounted.

## Cost and scheduling

The [planner](distributed.py) uses the last available successful main run's
elapsed milliseconds per selection, including container startup. It ignores
unknown names and invalid samples or changes to manifest, jobs or timeout.
Missing costs use path count times the median observed cost per path, or
just path count on a cold start. Longest selections go first to the least
loaded of up to twelve lanes. Registration order breaks cost ties and lane
index breaks load ties. Two lanes share a runner. History affects order only.

One build, up to six workers and one merge job have limits of 40, 45 and
10 minutes respectively. At full concurrency that allows 95 minutes of
execution along the longest dependency chain and up to 320 runner-minutes
in total, excluding queueing, retries and the separate five-minute certification job. Every worker downloads the image
and clones PHP. Merge also clones PHP. Check Actions job durations, archive
size, cache hits and per-selection times in the batch files before judging
the trade-off between elapsed time and total runner cost. These limits
provide no measured speedup estimate.

## Verify the result

Run the offline controls from the repository root.

~~~sh
python3 -B compatibility/ci/test_distributed.py
python3 -B compatibility/ci/test_known_failures.py
python3 -B compatibility/ci/test_refusals.py
python3 -B compatibility/ci/test_exceptions.py
python3 -B compatibility/ci/test_reviewed.py
python3 -B compatibility/ci/test_policy.py
python3 -B compatibility/census/test_census.py
actionlint .github/workflows/census{,-parallel}.yml
~~~

Workers validate full driver reports in memory, including counts, flags,
exact scheduling policy, case hashes, compiler and SDK identities. They
classify exceptions before discarding diagnostics. One-day batch artifacts
contain controls, timings, relative test names, verdicts, mode outcomes
and hashes. A canonical row hash catches conflicts even when different
diagnostics produce the same public verdict. The image also expires after
one day. Rerun all jobs if these artifacts have expired.

Merge checks every assignment and case against the registry, rejects missing,
duplicate or conflicting evidence and attributes overlaps to the first
registered selection. Rows for
[known Linux comparison failures](../census/README.md#known-linux-comparison-failures),
and pinned
[second-batch expectation-only comparisons](../census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases),
and only those, carry four transcript digests. Only the five
[truncated traces](../census/README.md#truncated-traces) also carry four
trace digests. Rows for
[reviewed second-batch refusals](../census/README.md#reviewed-second-batch-refusals)
also carry the driver's pack and link comparisons. Merge and certification
repeat the exact check and reject missing or changed evidence and
relabeled outcomes. Only a complete run produces the 30-day
`compatibility-php-census/census.json` artifact. A valid regression still
publishes the report and fails the job. Inspect unexpected rows and compare
the complete JSON with a single-host run using the same loaded image and
revision. The synthetic tests exercise this comparison without executing PHP.
An Actions run is required to verify cache reuse, transfers and real parity.
