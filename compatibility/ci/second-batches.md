# Second-batch Linux probe

**Status:** Retired. Since #470 all twelve batches are
[registered](../census/README.md#registered-second-batches) and the
[full Linux census](README.md#reproduce-the-release-census) measures them.
The scope step reports `registered` and the probe runs nothing. The module
stays to validate its frozen artifacts and to share the exception checks
with the census tests.

The twelve reviewed second batches hold 1,507 PHPT paths. They come from
#441. Before #470 they were not registered. Their review reports and the
offline preflight in #450 come from macOS. That preflight lists the Darwin SDK as a
registration blocker. The probe measures all twelve batches once, together,
with one Linux ARM64 compiler and one full SDK. It checks every row against
the reviewed Linux exceptions and repeats the five truncated Zend traces
twice more (#462). It publishes sanitized evidence. It registers nothing,
grants no credit and accepts no new exception.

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
6. Check each row against the reviewed Linux exceptions with the census
   functions and the Linux SDK: the 257 refusals (`evidence.refusal`), the
   23 expectation-only pins (`evidence.pattern_only`), the four unexecuted
   cases (`reviewed.accepted`) and the 20 known failures
   (`evidence.known_failure`).
7. Run the five [truncated traces](#truncated-traces) twice more, each run
   in a new container with a new staging directory, under the same policy.

The driver's stderr is discarded, because it can quote transcripts and
paths. Raw reports stay in memory and are never written to the runner or
uploaded.

### Truncated traces

Five expectation-only results of #460 print an uncaught stack trace whose
error handler received the staged file as an argument:
`Zend/tests/bug41209.phpt`, `bug45805.phpt`, `bug51394.phpt`,
`bug72101.phpt` and `bug74164.phpt`. PHP prints a string argument longer
than `zend.exception_string_param_max_len` (15 bytes) as its first 15 bytes
and `...`. The staged path starts with `/tmp/phpt-` and eight random
characters, so stock and run print five of them, for example
`'/tmp/phpt-k3x9a...'`. The driver's digest splits out only the whole
staging directory, so these stock and run digests change on every run.

The trace repeats run the unchanged driver through a short `python3 -c`
wrapper (`trace_driver`) in the same hardened container. The wrapper wraps
`phpt.transcript_digest`, keeps every driver digest as it is, and records a
second digest, `phpt.trace_digest`, with its span count, only for the five
PHPT hashes. Since #465 that function lives in the
[driver](../phpt.py), which records the same digest in each row's `traces`
field for these five hashes (`TRACE_TESTS`). The probe requires the
driver's field on exactly these rows, keeps it out of the published row
hash and rejects a repeat whose wrapper and driver digests differ. That
digest frames the transcript like the driver's, and in addition cuts out
exactly those 15 bytes, only where all of these hold:

- the line is a stack frame: `#N`, then the staged entry with its line
  (`<entry>(N)`) or `[internal function]`
- the cut argument is the frame's last string argument, followed by an
  integer line and the end of the frame
- the argument is the staged entry's first 15 bytes followed by exactly
  `...'`

Nothing else is normalized. A different suffix, length or prefix, another
file in the frame, the same text outside a frame and any other byte keep
their bytes in the hash. The digest also returns how many spans it cut in
each stage.

A trace counts as repeated only when both repeats:

- reproduce the probe's row: PHPT hash, `expectation_only`, `FAIL`,
  `EXPECTATION_MATCH`, stock exit 255, run passing, both targets failing and
  meeting the PHPT expectation
- reproduce the probe's VM and embedded digests as they are: the targets
  print the virtual path
- cut exactly one span in stock and run and none in the targets
- produce the same four trace digests

The repeats change no outcome, acceptance or pin here. The #463 repeats
are the evidence behind the census
[trace pins](../census/README.md#truncated-traces), which the census applies
with the Linux SDK. The probe still checks acceptance without the SDK, so
these five rows stay `unexpected` with `review: null`, as in #463.

### Time budget

The job has a 75-minute limit. Each distributed census worker has 45
minutes for about 1,347 of the 8,081 registered manifest rows, with two
lanes. The probe gives one runner 1,507 paths with two lanes, which is
about 1.12 times that share, plus the image build. In #453 the batches took
about 31 minutes. Each trace repeat holds five paths, a small fraction of
the smallest batch (29 paths, about 75 s). Each later push to a pull request that still changes a probe file
runs it again. A new push cancels the previous run.

## What it publishes

The job uploads `compatibility-php-second-batches`, which keeps
`second-batches.json` for 30 days. The probe builds it field by field and
checks it against a closed schema before writing. It holds:

- `schema: 2`. The #453 artifact has schema 1, without link diagnostics,
  review or traces, and `check_public` still accepts it.
- The tested revision, the PHP tag and commit, and the policy: 1 job, 30 s,
  2 lanes, transcript digests and 2 trace repeats.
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
  results, the stock exit code, the pack and link diagnostics, the reviewed
  external source hash and the per-mode expectation results. Then come the
  XFAIL flags and one complete-transcript digest per stage (`null` when the
  stage left none). `review` names the reviewed Linux exception the path
  belongs to (`refusal`, `expectation`, `unexecuted`, `known_failure` or
  `null`), and `verified` says whether the row met it exactly with the
  Linux SDK. Last comes the SHA-256 of the canonical driver row.
- `traces`: the five paths, both repeats with their status, seconds and
  rows (hash, status, verdict, outcome, modes, stock exit, expectations,
  driver digests, trace digests, cut spans per stage and row hash), and
  `repeated` per path.
- `review`: per class, the probe's rows and how many were verified, and for
  `trace` how many repeated.
- Totals: outcomes, unexpected rows, unexpected rows whose pack diagnostic
  matched stock and those whose link diagnostic did, statuses, mode
  results, digests per stage and `credited: 0`.

It holds no driver reason, excerpt, stdout, stderr, XFAIL reason or path
other than release test names. Errors publish and log only a fixed reason
code: `setup`, `stage`, `driver`, `evidence` or `identity`.

### Reading the result

- `complete`: all twelve batches and both trace repeats ran and validated,
  and all 1,507 paths have an outcome. Failures, skips and mismatches remain in the cases and counts
  exactly as the census would classify them. They do not fail the job.
- `incomplete`: at least one batch or trace repeat failed in the driver, in
  validation or on identity. The others keep their evidence. The job fails.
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
repeat. Since registration, the
[targeted sample](targeted.md#known-failures-in-the-sample) requests digests
for a batch with these paths and applies the census rule. The
[report preflight](../census/candidates/README.md#report-preflight)
applies the same rule as the census.

The same holds for the 257
[reviewed refusals](../census/README.md#reviewed-second-batch-refusals).
Their stock and run digests come from this probe's #453 run, which did not
record a link comparison. The probe keeps them `unexpected`. Since #462 it
publishes the driver's `link_diagnostic` and sets `verified` only when the
row meets the whole census refusal check, including pack and link `MATCH`.

The 23 pinned
[expectation-only comparisons](../census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases)
also come from #453 and also stay `unexpected` here. So do the four
reviewed skips and unsupported case: the census accepts them only on the
Linux SDK. The probe's outcomes, unexpected counts and #450 comparison stay
as frozen. `verified` and `review` show which rows the census would accept
on the Linux SDK. They are evidence only.

`check_public` rechecks each `verified` row from its public fields: the
reviewed PHPT hash, outcome, verdict, stock exit, modes, diagnostics and
pinned digests. For an unexecuted case it rebuilds the row hash from the
reviewed reason. It rejects any verified row without that evidence and
recomputes every count, review total and repeat result.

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
- a run where every reviewed exception is exact: 257, 23, 4 and 20
  verified, 257 pack and link matches, frozen unexpected counts and no
  credit, with private rows that miss the link or a digest left unverified
  and 16 forged review fields rejected
- the trace digest across two staging directories, against changed
  suffixes, lengths and prefixes, wrong files, unrelated strings and
  drift, and the container wrapper against a stand-in driver
- trace repeats with drift, wrong span counts, changed target digests,
  failed, missing or extra evidence, wrapper digests that differ from the
  driver's, and 12 forged trace fields
- driver trace digests missing from a trace row, present on another row or
  without a matching driver digest, and a row hash without them
- schema 1 summaries, including mixed-in schema 2 fields

To check the pinned macOS baseline against the private review reports,
point `PHPC_SECOND_BATCH_REPORTS` at a directory with one `<batch>.json` per
batch. To check that the frozen #453 artifact still validates, point
`PHPC_SECOND_BATCH_PROBE` at its `second-batches.json`. Without them, the
tests report themselves as skipped.

The repeats are not run locally: they need the Linux census image. After CI,
download `compatibility-php-second-batches` and check it:

~~~sh
python3 -B -c 'import json, sys; sys.path.insert(0, "compatibility/ci"); import second_batches as p
d = p.check_public(json.load(open(sys.argv[1]))); print(d["status"], d["review"], d["traces"]["repeated"])' \
  second-batches.json
~~~

## After registration

#470 registered all twelve batches. See
[Registration](../census/candidates/README.md#registration). The scope
step now reports `registered`, and a forced `run` fails at setup before it
stages anything. The offline controls simulate the earlier registry in
memory, so they still check the run, the public schema and the frozen
#453, #463 and #469 artifacts. The workflow keeps running these controls
when a pull request changes a probe file. The probe module stays because
`check_public` validates those artifacts and the exception tests use its
helpers.
