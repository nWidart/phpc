# Targeted PHP checks

Call [targeted.yml](../../.github/workflows/targeted.yml) from a pull request job
with `contents: read` and no inputs. The job checks out the tested merge with
both parents. It compares the first parent’s tree with the merge tree, so base
changes already present in both trees do not expand the sample. Git returns
NUL-separated names with rename detection disabled. Moves contribute both
names, including the deleted source. A missing parent or wrong revision fails
the job.

## What runs

The [selector](targeted.py) uses the current [reviewed registry](../census/evidence.py).
It verifies the PHP 8.4.29 tag, inventory, manifest digests, scopes, overlaps
and staged bytes with the same checks as the census. New files at
`compatibility/shards/<name>/php-8.4.29.sha256` can precede registration.
The job checks each LF-terminated digest and path against the pinned release
and rejects duplicates and overlaps with registered or pending selections.
It marks valid additions as awaiting registration and runs the broad sample
without staging the new cases. Edits or deletions of unregistered pins and
unsupported changes to compatibility manifests or inventory pins fail the job.
Deleting or corrupting a registered manifest also fails verification.

1. Four fixed upstream cases cover addition, argument unpacking, array
   unpacking and arrow functions in run, VM and embedded modes.
2. Known paths in `FOCUS` add 16 cases per affected selection. Combine
   every matching group. For example, the table parser exercises array
   transformations and Zend offsets alongside the earlier array selections.
   Property tests cover reflection, class behavior, lazy objects and property
   hooks. Method tests also cover traits and dynamic invocation. The scope
   selections join the array, byte string and closure groups. JSON changes
   include all JSON cases from the two legacy manifests.
   Files under a registered selection directory target that selection.
   A changed registered manifest requests all its cases in all modes.
3. The VM test file adds four cases per selection in run and VM modes.
   Shared inputs, including VM loaders,
   unknown paths and an empty diff add four per selection with at least one
   embedded case per selection. Focused samples also include at least one
   embedded case. Markdown alone adds nothing to the smoke sample.
4. Requests combine by union. Cases rank by SHA-256 of their upstream path,
   independent of manifest order or PR revision. The first requesting selection
   owns a shared case. The strongest mode request wins. Reviewed diagnostic,
   dump, skip and unsupported exceptions, upstream XFAILs, unseeded values
   and known Linux comparison failures always run in all modes when sampled.
   This changes only their modes, never which cases are sampled.

The driver runs the smoke batch first, then the cheaper run and VM batch,
then remaining embedded comparisons. Every batch uses a fresh unprivileged,
network-disabled, read-only container with temporary scratch storage and a
read-only mount of verified cases. The two-mode driver uses the SDK CLI on
PATH. Its runtime and compiler fingerprints must match the smoke batch.
Full batches additionally require the same Linux ARM64 SDK. The check rejects
missing rows, changed hashes, inconsistent exits, skips, unsupported tests
and unexpected failures. Only full batches can use the census gate’s reviewed
exceptions. A two-mode batch that contains a reviewed exception fails the job.

## Read the artifact

Download `compatibility-php-targeted/targeted.json`. Schema 1 uses
`kind: targeted` and records the merge `revision`, `base` and `head`.
Status is `ok`, `regression` or `error`. Setup errors can omit parent and
selection details. Inspect the job log for raw diagnostics.

- `changed`, `broad_inputs`, `vm_inputs` and `invalid_pins` explain the diff.
  `selected` and `skipped` give reasons and excluded counts per manifest.
  Sample counts precede overlap removal. Planned mode counts use unique owners.
- `counts` records unique selected, reported and unexpected cases.
  `results` and `outcomes` retain strict outcomes even for accepted exceptions.
  A two-mode failure is recorded as `driver_failure`. A null mode has no result.
- `modes` counts driver PASS and FAIL flags. `executed` is a lower bound on
  confirmed executions. It includes strict passes and completed behavioral
  comparisons. It excludes failed pack or link attempts and ambiguous failures.
  Never add these partial results to census totals or coverage percentages.
- `timing.seconds` measures wall time from the first job step through validation,
  including checkout, controls, cache lookup, image build and PHP checkout.
  Queue time, runner provisioning, artifact upload and sibling jobs are outside
  this interval. `within_goal` compares completed runs to 600 seconds. Errors
  have no goal verdict. A slow run alone does not fail compatibility.
  `batches` reports individual container and validation times. Compare warm
  and cold builds separately using the BuildKit log. PRs only read the cache.

## Source-read probe

When the tested merge changes an input of the
[source-read probe](../shards/zend-direct-f-z-2/README.md#linux-probe), the
same job runs the 20 pinned script-read cases from `zend-direct-f-z-2` once
more with transcript digests, after the targeted sample and its artifact.
It reuses the image, the PHP checkout and the container isolation. It
publishes a separate sanitized `compatibility-php-source-read-probe`
artifact with identities, statuses, exit codes and digests only. It does
not change the targeted selection, results, gate or timing. An incomplete
or failed probe fails the job; PHP failures alone do not.

## Known failures in the sample

A full batch that contains a
[known Linux comparison failure](../census/README.md#known-linux-comparison-failures)
runs with `--transcript-digests`. No other batch requests digests. The
report must carry the digest flag exactly when the batch requested it,
otherwise the job fails. The sample then applies the census rule. A row
stops being unexpected only on the Linux SDK, with all four digests equal
to the pins. It stays `comparison_failure` with its failed modes and earns
no credit. Missing, changed or swapped digests, a relabeled outcome or a
pass that still shows the reviewed failure transcript stay unexpected. The
artifact records the four digests for these rows only. Since #470 the
`zend-direct-f-z-2` batch is registered, so a sample can include these
paths. A narrow change samples `array-extra-2` with its first batch's
array focus and `zend-type-declarations-2` with the call focus. Shared or
unknown inputs sample every second batch.

The [reviewed second-batch refusals](../census/README.md#reviewed-second-batch-refusals)
follow the same rule. A sampled refusal path runs in all modes, and its
batch requests digests. The row stops being unexpected only on the Linux
SDK, with the pinned stock and run digests, no target digest and both the
pack and the link output equal to stock. It stays `harness_error` and earns
no credit. Its artifact row also records the two comparisons.

The 28 pinned
[second-batch expectation-only comparisons](../census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases)
follow the known failure rule too. Their row stops being unexpected only on
the Linux SDK, with the pinned stock exit status and all four digests. For
the five [truncated traces](../census/README.md#truncated-traces) the stock
and run digests need only exist, and all four trace digests must equal the
pins. Their artifact row also records the trace digests. It stays
`expectation_only` and earns no credit. The four reviewed second-batch
skips and unsupported case run in all modes like the other unexecuted
exceptions. They need their exact reason and the Linux SDK, which every
full batch checks, with or without digests.

## Verify locally

Run the offline controls with `python3 -B compatibility/ci/test_targeted.py`.
For a Linux ARM64 integration check, use a disposable checkout of a tested
two-parent merge and a clean checkout of the PHP 8.4.29 tag. Build the
`phpc-census` image from that merge using the workflow’s tracked inputs, then run

```sh
python3 -B compatibility/ci/targeted.py /path/to/php-src "$(git rev-parse HEAD)" /tmp/targeted.json
```

Without `--start`, the clock starts at driver invocation and omits image
preparation. Local driver times cannot establish hosted PR turnaround.
