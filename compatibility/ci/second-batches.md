# Second-batch Linux probe

The twelve reviewed second batches hold 1,507 PHPT paths. They come from
#441 and are not registered yet. Their review reports and the offline
preflight in #450 come from macOS. That preflight lists the Darwin SDK as a
registration blocker. The probe measures all twelve batches once, together,
with one Linux ARM64 compiler and one full SDK. It publishes sanitized
evidence. It registers nothing, grants no credit and accepts no new
exception.

## When it runs

The [second-batch workflow](../../.github/workflows/second-batches.yml)
starts only for a pull request that changes one of the probe's own files:

- [`second_batches.py`](second_batches.py)
- [`test_second_batches.py`](test_second_batches.py)
- `.github/workflows/second-batches.yml`

Other inputs never start it, including the driver, the runner, the
compiler, manifests and documentation. The ordinary targeted selection, the
full census, their gates and their timing stay as they are.

The workflow first runs the offline controls. Then `second_batches.py scope`
checks the tested merge commit and writes `run` and `reason` outputs:

| `reason` | `run` | Meaning |
| --- | --- | --- |
| `probe-input` | `true` | The merge changes a probe file and no batch is registered. |
| `no-probe-input` | `false` | The merge does not change a probe file. |
| `registered` | `false` | All twelve batches are registered. The census measures them now. |

A skip is never silent. The job adds a notice and a line to the step summary
with the reason, and publishes no artifact. When only some of the batches
are registered, the scope step fails the job.

## What it runs

On one `ubuntu-24.04-arm` runner, the job takes these steps:

1. Build the `census` target of the Linux SDK Dockerfile. It reads the SDK
   cache but never writes to it, as the targeted job does.
2. Clone the `php-8.4.29` tag.
3. Run the #441 checks through
   [`candidates.py`](../census/candidates/README.md#second-batches): the
   frozen release inventory and candidate summary, each batch's reviewed case
   count and manifest SHA-256, the original scope, the remaining pool and
   disjoint batches. The counts and digests are pinned in `BATCHES`, taken
   from each batch review. The tests check them against the manifests and
   review READMEs.
4. Stage exactly the 1,507 PHPTs and the one reviewed `FILE_EXTERNAL`
   source, after checking each against its release hash.
5. Run each batch once through the census runner
   ([`reviewed.run_selection`](reviewed.py)). Each batch runs in its own
   container with no network, a read-only filesystem, all capabilities
   dropped and user 65534. The policy is the census policy for a scoped
   selection: 1 job and a 30 s timeout. The full SDK baseline and embedded
   mode are on. The driver also gets `--transcript-digests` (#447). Two
   containers run at a time, largest batches first.

The driver's stderr is discarded, because it can quote transcripts and
paths. Raw reports stay in memory and are never written to the runner or
uploaded.

### Time budget

The job has a 75-minute limit. The probe has not run on Linux yet. Each
distributed census worker has 45 minutes for about 1,347 of the 8,081
registered manifest rows, with two lanes. The probe gives one runner 1,507
paths with two lanes, which is about 1.12 times that share, plus the image
build. Each later push to a pull request that still changes a probe file
runs it again. A new push cancels the previous run.

## What it publishes

The job uploads `compatibility-php-second-batches`, which keeps
`second-batches.json` for 30 days. The probe builds it field by field and
checks it against a closed schema before writing. It holds:

- The tested revision, the PHP tag and commit, and the policy: 1 job, 30 s,
  2 lanes and transcript digests.
- The compiler hash, the SDK identity and fingerprint, and the runtime. All
  twelve reports must share one identity, with the
  `phpc-8.4.29-linux-aarch64-v2` SDK on Linux arm64.
- `credit: "none"` and `registered: false`.
- For each batch: its reviewed size and manifest digest, `status` (`ok`,
  `driver`, `evidence` or `identity`) and elapsed seconds. It also holds
  the outcome counts, the counts the public census would not accept, and
  the SHA-256 of the per-path assignment. A `macos` object pins the same
  values from the #450 review reports, and `matches_macos` compares the two.
- For each path: the batch, the test hash, status, verdict and census
  outcome. It also holds `unexpected`, which is true when the public census
  would not accept the row. Then come the `run`, `vm` and `embedded`
  results, the stock exit code, the pack diagnostic, the reviewed external
  source hash and the per-mode expectation results. Last come the XFAIL
  flags, one complete-transcript digest per stage (`null` when the stage
  left none) and the SHA-256 of the canonical driver row.
- Totals: outcomes, unexpected rows, unexpected rows whose pack diagnostic
  matched stock, statuses, mode results, digests per stage and
  `credited: 0`.

It holds no driver reason, excerpt, stdout, stderr, XFAIL reason or path
other than release test names. Errors publish and log only a fixed reason
code: `setup`, `stage`, `driver`, `evidence` or `identity`.

### Reading the result

- `complete`: all twelve batches ran and validated, and all 1,507 paths have
  an outcome. Failures, skips and mismatches remain in the cases and counts
  exactly as the census would classify them. They do not fail the job.
- `incomplete`: at least one batch failed in the driver, in validation or on
  identity. The other batches keep their evidence. The job fails.
- `error`: setup, release or batch checks, or staging failed before any
  evidence. The summary holds no cases. The job fails.

Compare a batch with the macOS review only through `matches_macos`. An
equal assignment digest means the same outcome and acceptance for every
path in that batch. A different digest does not say which path changed,
because the macOS per-path outcomes are not public. Look up the Linux
outcome of each path in the cases. A digest equal across runs shows the
same complete transcript, apart from the staging directory. It does not
show agreement with stock. See the
[driver guide](../README.md#reading-results).

The [#450 preflight](../census/candidates/README.md#second-batches) listed
two blocker classes. These were the Darwin SDK target and 309 rows the
public census would not accept: 257 `harness_error` (all pack refusals with
a matching pack diagnostic), 28 `expectation_only`, 20 `comparison_failure`,
3 `skip` and 1 `unsupported`. The probe reports the Linux values of the same
classes. It never turns them into exceptions or registrations.

The probe does not apply the
[known Linux comparison failures](../census/README.md#known-linux-comparison-failures).
It removes the digests before classification and checks acceptance without
the SDK binding, so the 20 script reads stay `unexpected` here, as in its
#450 baseline. Its per-path digests remain the evidence that the pins
repeat. After registration, the
[targeted sample](targeted.md#known-failures-in-the-sample) requests digests
for a batch with these paths and applies the census rule. The
[report preflight](../census/candidates/README.md#report-preflight)
applies the same rule as the census.

The same holds for the 257
[reviewed refusals](../census/README.md#reviewed-second-batch-refusals).
Their stock and run digests come from this probe's #453 run, which did not
record a link comparison. The probe keeps them `unexpected` and does not
publish the driver's `link_diagnostic`.

The 23 pinned
[expectation-only comparisons](../census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases)
also come from #453 and also stay `unexpected` here. The four reviewed
skips and unsupported case are different: their acceptance needs only the
exact reason, not the SDK. If the probe runs again, those four rows are no
longer `unexpected`, so `matches_macos.unexpected` turns false for
`dom-extra-2`, `standard-values-2` and `zend-features-n-z-2`. The probe
code and its other outcomes do not change.

## Verify locally

The controls run offline in about two seconds. They need no PHP, Docker or
Git:

~~~sh
python3 -B compatibility/ci/test_second_batches.py
~~~

They check:

- the pins against the manifests and review READMEs
- the macOS baseline against the #450 totals
- the trigger list, the scope rules and the workflow conditions
- the runner command, including the unchanged command for registered
  selections
- a complete synthetic run of all 1,507 paths, including pack refusals,
  expectation matches, skips, the reviewed XFAIL and the unseeded random
  cases
- a failed batch that keeps the others
- negative controls for jobs, timeout, revision, baseline, platform,
  missing digests and unreviewed external sources
- error paths that must not leak private text
- 40 forged public fields

To check the pinned macOS baseline against the private review reports,
point `PHPC_SECOND_BATCH_REPORTS` at a directory with one `<batch>.json` per
batch. Without it, the test reports itself as skipped.

## Before registration

The probe does not replace registration. Registration remains a separate
change: see
[Before registration](../census/candidates/README.md#before-registration).
After all twelve batches are registered, the scope step reports
`registered` and the probe stops running. Delete it in the same change.
