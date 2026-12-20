# Upstream PHPT census

Verified coverage answers one question. For one compiler revision, binary and
SDK profile, how many tracked PHPTs in a PHP release have strict evidence of
agreement? Each path has equal weight within its release. The number cannot
estimate the fraction of language features supported or prove native execution.

## Verify the inventory

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Supply trusted local php-src repositories containing the tags and their objects.
These commands read Git objects and print metadata. They never check out files,
fetch missing objects, invoke PHP or run any PHPT section.

~~~sh
census=compatibility/census
for version in 8.4.29 8.3.38; do
    repo="$HOME/Sites/php/php-src-$version"
    python3 -B "$census/inventory.py" "$version" "$repo" |
        cmp - "$census/php-$version.shards" || exit 1
done
~~~

| Release and manifest | Zend | tests | ext | sapi | All paths | Shards |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [8.4.29](php-8.4.29.shards) | 5,086 | 872 | 15,372 | 390 | 21,720 | 136 |
| [8.3.38](php-8.3.38.shards) | 4,397 | 869 | 14,116 | 363 | 19,745 | 131 |

The first line pins the tag, peeled commit and path count. The indexer walks
the complete tree, checks each regular `.phpt` object's Git ID against its
bytes and hashes the raw content with SHA-256. Identical blobs at different
paths count separately. Dirty files and untracked files have no effect.

Each remaining line records the SHA-256, path count and name of one shard.
Suites are `Zend`, `tests`, each `ext/<extension>` and each `sapi/<interface>`.
Within each suite, sort paths lexicographically and take consecutive groups of
up to 256. The digest covers every line of the expanded manifest in order
(lowercase SHA-256, two spaces, exact relative path, LF, encoded as UTF-8).
This freezes every path and digest without storing upstream source. Both
tools check the complete frozen manifest before producing results.

~~~sh
repo="$HOME/Sites/php/php-src-8.4.29"
python3 -B "$census/inventory.py" 8.4.29 "$repo" --shard sapi/cli/001
python3 -B "$census/inventory.py" 8.4.29 "$repo" --shard all | wc -l
~~~

Shard membership grants no permission to run tests. PHPTs can execute arbitrary
code, including in setup and cleanup. Review each program and its dependencies
before any separate measurement.

## Import existing private reports

The only profile here is `sdk-full`. Use raw JSON from one or more reviewed
selections for the same release. The [90-case selection](../upstream/README.md),
[Zend calls](../shards/zend-calls/README.md),
[standard arrays](../shards/standard-array/README.md),
[standard strings](../shards/standard-strings/README.md),
[Zend objects](../shards/zend-objects/README.md) and the six additions in
the [twelve-report snapshot](#twelve-report-snapshot) require 8.4.29.
The [next fourteen](#twenty-six-report-snapshot),
[next fifteen](#forty-one-report-snapshot),
[next nineteen](#sixty-report-snapshot) and the
[twelve second batches](#registered-second-batches) also require 8.4.29.
The [64-case selection](../stdlib/README.md#compare-runtime-baselines)
supports both releases. All require the SDK CLI baseline, full v2 registry,
relocatable VM and linked embedded execution. Keep raw reports, provenance
and diagnostics outside the checkout. The public JSON projection omits
evidence required by this importer.

Set `private` to the private report directory and `revision` to the **full
commit used to build the tested phpc binary**. For reports with that
`compiler_revision`, run the following command. Omit a `--report` pair to
account for a single selection.

~~~sh
umask 077
python3 -B "$census/evidence.py" 8.4.29 "$repo" --profile sdk-full \
    --revision "$revision" \
    --report upstream "$private/upstream.json" \
    --report stdlib "$private/stdlib.json"
~~~

### Reports with a null compiler revision

A null value needs independent build evidence. Never infer the revision from
the current checkout, a similar source tree or the report date. If you cannot
verify the binary against a clean build or a trusted build record, leave the
cases unmeasured. Preserve the original reports byte for byte.

For a verified build, set `compiler` to the exact binary and `source` to a
description of the build record tying it to `revision`. This example creates
a private sidecar for both reports and refuses to overwrite an existing one.

~~~sh
python3 - "$private" "$revision" "$compiler" "$source" <<'PY'
import hashlib, json, sys
from pathlib import Path

directory, revision, compiler, source = sys.argv[1:]
root = Path(directory)
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

record = dict(compiler_revision=revision, phpc_sha256=digest(Path(compiler)),
              source=source, reports={name: digest(root / (name + ".json"))
                                      for name in ("upstream", "stdlib")})
with (root / "provenance.json").open("x") as stream:
    json.dump(record, stream, indent=2)
PY
python3 -B "$census/evidence.py" 8.4.29 "$repo" --profile sdk-full \
    --revision "$revision" --provenance "$private/provenance.json" \
    --report upstream "$private/upstream.json" \
    --report stdlib "$private/stdlib.json"
~~~

The sidecar binds the exact report set, raw file hashes, binary digest and
revision. It cannot override a recorded revision. The summary marks external
provenance. Build attribution and the authenticity of the original driver
reports remain the operator's responsibility.

## Read the counts

[Driver validation](../ci/compare.py) checks status, mode totals, verdicts,
stock exits and runtime fingerprints. The importer additionally requires
complete reviewed selections with matching release paths and hashes. The
90-case wrapper uses one or two workers and a 30-second timeout. The 64-case
wrapper uses one worker and 45 seconds. Each selection under `shards/` requires
one worker and 30 seconds. All reports must share the same compiler digest,
revision and complete SDK fingerprint, including the stock runtime. The
eight paths shared by upstream and stdlib count once. Conflicting rows,
missing identities, duplicate JSON keys and incomplete comparisons invalidate
the import. Exit 2 means invalid input. Exit 0 means the accounting succeeded,
even when comparisons failed.

| Count | Evidence |
| --- | --- |
| `pass` | Stock satisfied the PHPT expectation. Run, VM execution and the linked program all matched its exit, stdout and stderr under the [driver's path rules](../README.md#reading-results). Matching nonzero exits qualify. |
| `comparison_failure` | Completed comparisons differ in exit status or output beyond the expectation-only case. |
| `matching_rejection` | VM packing reproduced the stock diagnostic. No VM program executed. |
| `expectation_only` | Every differing mode still satisfied the PHPT expectation. Strict output differed. |
| `xfail` | A [reviewed upstream XFAIL](#upstream-xfail-cases). Stock missed the PHPT expectation as the release declares, and every mode reproduced stock exactly. |
| `diagnostic_only` | A [reviewed unseeded transcript](#unseeded-transcripts). Stock and every mode met the PHPT expectation with the same exit status and stderr. Any strict agreement is chance. |
| `skip`, `unsupported` | The driver skipped the case or could not support its requirements. |
| `harness_error` | Stock verification failed, a process failed, or the report cannot establish a completed comparison, including other pack or link failures. |
| `unmeasured` | No imported row for this release path. |

**Verified coverage** divides passes by all tracked release paths, including
every other bucket. **Tested agreement** divides the same passes by passes
plus comparison failures and expectation-only cases. A zero tested denominator
gives a null percentage. Never add percentages across releases or profiles.
An `xfail` earns no credit in either ratio, because stock itself fails the
test. A `diagnostic_only` result earns none either, because its strict
result does not reproduce from run to run. Both stay in the verified
denominator like every other tracked path.

### Upstream XFAIL cases

A PHPT with an `--XFAIL--` section declares that stock PHP fails its own
expectation. The [driver](../phpt.py) reports such a case as `FAIL` with
verdict `XFAIL` when stock misses the expectation and every mode reproduces
stock exactly. It reports `XPASS` when stock unexpectedly satisfies it.

The census accepts XFAIL evidence only for entries in `XFAILS` in
[evidence.py](evidence.py). Each entry binds the release PHPT hash to the
exact reason text of its XFAIL section. Once stock completes, a row for that
PHPT must record exactly this reason with stock expectation `DIFFER`. The
import rejects a changed reason or hash, an `XPASS`, a strict pass, an
expectation-only claim and any XFAIL field on another path. A failed mode
keeps its ordinary `comparison_failure` or `harness_error` outcome. A skip,
unsupported case or stock failure keeps its own outcome too.

The [ledger](../ledger/README.md) gives the path `xfail` in every view, and
the reviewed CI gate accepts it without credit. Earlier reports contain no
XFAIL rows, so their outcomes do not change. Since #470 the registered
`spl-extra-2` batch contains the reviewed XFAIL below.

| PHPT | Reason |
| --- | --- |
| `ext/spl/tests/gh10519.phpt` | The fix for this was bad |

### Unseeded transcripts

Some PHPTs print a value from an unseeded engine, and their `EXPECTF`
accepts any such value. Stock and the candidate modes can print different
values on every run, so a strict pass or difference only reflects chance.
The census never gives these paths strict credit. It does not normalize
the values, rerun the case or change the driver comparison.

The census treats a row as `diagnostic_only` only for entries in
`UNSEEDED` in [evidence.py](evidence.py). Each entry binds the release PHPT
hash to the value it prints. Stock must complete and meet the expectation.
Every mode must execute. A mode either reproduces stock exactly or fails
with only a stdout difference and an independent expectation `MATCH`. A
chance strict pass becomes `diagnostic_only` too. The import rejects a
changed hash, an expectation claim for a mode that did not fail, a missing
match, and an expectation-only claim with an exit or stderr difference.

Real failures keep their ordinary outcome. A missed expectation or a changed
exit status or stderr stays a `comparison_failure`. A timeout, signal, pack
or link failure stays a `harness_error`. A skip, unsupported case or stock
failure keeps its own outcome. The [ledger](../ledger/README.md) gives the
path `diagnostic_only` in every view, so a mode that matched stock by chance
earns no mode credit either. The reviewed CI gate, distributed merge and
certificate accept the outcome only for these paths and never accept a
strict pass for them.

The three entries come from the
[second core extension batch](../shards/core-extensions-2/README.md#expectation-only-matches).
That batch is registered since #470. Earlier reports contain none of
these paths, so their outcomes and scores do not change.

| PHPT | Unseeded value |
| --- | --- |
| `ext/random/tests/01_functions/bug46587.phpt` | `mt_rand(3, 8)` |
| `ext/random/tests/01_functions/lcg_value_deprecation.phpt` | `lcg_value()` |
| `ext/random/tests/03_randomizer/methods/getFloat_error.phpt` | `Randomizer::getFloat(1.0, 1.0 + PHP_FLOAT_EPSILON)` on the default secure engine |

These paths give no evidence of agreement on the printed values. The
diagnostic shows only that each mode completed with output the PHPT accepts.

### Known Linux comparison failures

`KNOWN_FAILURES` in [evidence.py](evidence.py) lists 20 reviewed
comparison failures that the gate may report separately instead of as
unexpected. They are the
[script reads](../shards/zend-direct-f-z-2/README.md#linux-pins) in
`zend-direct-f-z-2`. Each entry binds the release PHPT hash, which the shard
manifest and the release inventory also pin, to four complete transcript
digests from `--transcript-digests`: stock, run, VM and embedded. The
digests come from two independent Linux ARM64 runs, #449 and #453, which
agreed on every digest. Only `phpc-8.4.29-linux-aarch64-v2` qualifies.

A known failure changes acceptance only. Its row keeps the
`comparison_failure` outcome and the failed VM and embedded modes. It
counts in the tested agreement denominator and earns no coverage credit.
The gate stops treating it as unexpected only when all of these hold:

- the report is from the Linux SDK above and was run with transcript digests
- the PHPT hash matches
- stock exited 0, run passed, and both VM and embedded failed
- there is no pack diagnostic, XFAIL or external source
- the verdict is `FAIL`
- all four digests equal the pins, each checked against its own stage

Anything else keeps its ordinary outcome and stays unexpected: a changed
or missing digest, swapped targets, another exit status, an expectation
match, a timeout or a different failed mode. A genuine fix stays a strict
pass with full credit. It must carry all four digests, and neither target
digest may equal its pinned failure.

The census runner requests digests only for a selection that contains a
known failure path, so every other selection runs the same command as
before. The [targeted sample](../ci/targeted.md#known-failures-in-the-sample)
does the same per batch and runs every sampled known path in all modes. Worker rows and `census.json` rows for these paths, and only
these, carry the four digests. The distributed merge and the
[certificate](../ci/certify.py) reject missing, extra or changed digests, a
known failure relabeled as another outcome and a pass that still shows a
reviewed failure transcript. The certificate reports how many known
failures it accepted. The `zend-direct-f-z-2` batch is registered since
#470. Earlier reports contain none of these paths, so their outcomes and
scores do not change.

### Reviewed second-batch refusals

[`php-8.4.29.refusals`](php-8.4.29.refusals) lists 257 reviewed
pre-execution refusals from six second batches, registered since #470:
`zend-type-declarations-2` (115), `zend-features-n-z-2` (75),
`zend-direct-f-z-2` (29), `zend-bugs-high-2` (15), `zend-features-a-m-2`
(15) and `zend-bugs-low-2` (8). Each line holds the release PHPT hash, which
the batch manifest also pins, the complete stock and run transcript digests
from the Linux ARM64 probe in #453, and the path. In both the macOS review
behind #450 and that probe, stock exited 255 with a compile-time diagnostic,
phpc run matched it, and pack refused with the same output as stock. Neither
run compared the complete link output with stock, so the pins say nothing
about the embedded link. `REFUSALS` in [evidence.py](evidence.py) loads the
file only when its SHA-256 equals `REFUSAL_PINS_SHA256` and it holds exactly
257 sorted, unique entries. Only `phpc-8.4.29-linux-aarch64-v2` qualifies.

A refusal changes acceptance only. Its row keeps the `harness_error`
outcome and the failed VM and embedded modes. No target ran, so it is
neither a strict match nor a tested comparison and earns no credit. The gate
stops treating it as unexpected only when all of these hold:

- the report is from the Linux SDK above and was run with transcript digests
- the PHPT hash matches
- stock exited 255, run passed, and both VM and embedded failed
- the reason starts with the refused pack and holds the refused link
- the driver recorded `pack_diagnostic` and `link_diagnostic` as `MATCH`:
  the complete raw exit status, stdout and stderr of both refusals equal
  stock, and neither left any output under the case's staging directory
- there is no expectation result, XFAIL or external source
- the verdict is `FAIL`
- the stock and run digests equal the pins, and no target has a digest

Anything else keeps its ordinary outcome and stays unexpected. That
includes output that differs only after the 300-byte reason preview, a pack
or link that left a file behind, a staging directory the driver could not
list completely, a link timeout, a changed or missing digest, a
failed run, the macOS SDK and reports without digests. A genuine fix stays a
strict pass with full credit only when it carries a digest for every stage.

The census runner and the targeted sample request digests for a selection
or batch that contains a refusal path, as for known failures. Worker rows
and `census.json` rows for these paths, and only these, carry the four stage
digests and a `diagnostics` object with the `pack` and `link` comparisons.
The distributed merge and the [certificate](../ci/certify.py) repeat the
check and reject missing, extra or changed evidence, a refusal relabeled as
another outcome and a pass without a digest for every target. The
certificate reports how many refusals it accepted. These pins are separate
from `REJECTIONS` and every other reviewed exception, which keep their own
checks. Earlier reports contain none of these paths, so their outcomes
and scores do not change.

[`test_refusals.py`](../ci/test_refusals.py) runs offline and checks the
pins, the gate, the merge, the certificate and negative controls. To check
the pins against the private evidence, point `PHPC_REFUSAL_EVIDENCE` at a
directory with the #453 `second-batches.json`, the twelve macOS
`<batch>.json` reports from #450 under `macos/` and a checkout of the
`php-8.4.29` tag under `php-src/`. Without it, that test reports itself as
skipped.

### Reviewed second-batch expectation-only and unexecuted cases

The Linux ARM64 probe in #453 found 28 expectation-only comparisons, three
skips and one unsupported case in the second batches. The
macOS review behind #450 found the same outcome, stock exit and modes for
each. Issue #460 reviewed all 32 against the `php-8.4.29` release PHPTs and
the [driver](../phpt.py).

In each expectation-only case stock and phpc run agreed. VM and embedded
changed only stdout and still met the PHPT's own EXPECTF pattern, with the
stock exit status and stderr. Each script prints its staged path, or a
value built from it, with its byte count or as a trace argument. Stock
prints the staging path, `/tmp/phpt-` plus eight random characters on the
Linux runner. Both targets print the shorter virtual `/__phpc__` path.

`EXPECTATION_ONLY` in [evidence.py](evidence.py) pins all 28. For 23 it
holds the PHPT hash, the stock exit status and all four complete transcript
digests from #453. The staging directory always has the same length, and
the digest splits out its exact bytes, so these digests repeat across runs:
the #463 replay reproduced all 23. A digest that does not repeat keeps its
row unexpected, which fails closed. The other five are
[truncated traces](#truncated-traces), pinned through trace digests. Only
`phpc-8.4.29-linux-aarch64-v2` qualifies. A pinned row keeps the
`expectation_only` outcome, its failed VM and embedded modes and its place
in the tested denominator. It earns no credit. The gate stops treating it
as unexpected only when all of these hold:

- the report is from the Linux SDK above and was run with transcript digests
- the PHPT hash and the stock exit status match
- run passed, and both VM and embedded failed and met the PHPT expectation
- the verdict is `EXPECTATION_MATCH`
- there is no pack or link diagnostic, XFAIL or external source
- all four digests equal the pins, or for a truncated trace, all four
  driver digests are present, the VM and embedded digests and all four trace
  digests equal the pins

Anything else keeps its ordinary outcome and stays unexpected. A genuine fix
stays a strict pass with full credit only when it carries a digest for every
stage and neither target digest equals its pin. A truncated trace also needs
a trace digest for every stage, neither target trace digest equal to its
pin. The census runner, the
targeted sample, the distributed merge and the
[certificate](../ci/certify.py) treat these paths like the
[known failures](#known-linux-comparison-failures): only their rows carry
the four digests, only the truncated traces also carry four trace digests,
and missing, extra, changed or relabeled evidence fails. The certificate
reports how many it accepted: 28 with all twelve batches registered.

#### Truncated traces

`Zend/tests/bug41209.phpt`, `bug45805.phpt`, `bug51394.phpt`,
`bug72101.phpt` and `bug74164.phpt` (#465) print an uncaught stack trace
whose error handler received the staged file as an argument. PHP prints a
string argument longer than `zend.exception_string_param_max_len` (15
bytes) as its first 15 bytes and `...`: `'/tmp/phpt-k3x9a...'`. That keeps
five random characters of the staging directory. The driver digest cannot
split out a partial directory name, so their stock and run digests change
on every run. The targets print the virtual path, so their digests repeat.

Since #465 the [driver](../phpt.py) records a `traces` object beside
`transcripts` for exactly these five release PHPT hashes (`TRACE_TESTS`).
Each trace digest is `trace_digest()`, moved unchanged from the
[second-batch probe](../ci/second-batches.md#truncated-traces). It cuts out
only those 15 bytes in verified stack frames and changes on any other byte.
`TRACE_EXPECTATIONS` lists the paths whose pins hold `traces`. Each pin
holds the PHPT hash, stock exit 255, the VM and embedded transcript digests
and the four trace digests, with no stock or run transcript digest. A row
stays `expectation_only` with no credit, and stops being unexpected only
when it meets every condition above, still carries a well-formed stock and
run digest, and carries exactly the pinned trace digests.

The evidence comes from private artifacts that are not in Git:

- The #453 probe, at `ff215ea048f887ea8d52f7b54a132b2de52716bd`, gave the
  same PHPT hashes, stock exit and VM and embedded digests as the pins.
- The #463 replay, at `31d9e421fa361e3897765954d304d93ec09ce72e`, ran each
  path in its batch container and in two new repeat containers. All three
  gave the pinned VM and embedded digests. Both repeats gave the pinned
  trace digests, with one cut span in stock and run and none in the
  targets.

The three #463 containers gave three different stock and run transcript
digests for each path, so none is pinned.

Limits: the pins describe one SDK and the Linux ARM64 runtime, whose
staging path is `/tmp/phpt-` plus eight characters, and PHP's default
15-byte limit. Any other SDK stays unexpected as before. The #463 repeats
recorded trace digests through the probe's wrapper, with the same function
the driver now calls. No census run has recorded the driver's own `traces`
field yet. The first full Linux census after #470 is the first to record
it for these paths.

The four unexecuted cases join `UNEXECUTED` in
[reviewed.py](../ci/reviewed.py) with their exact reasons, through
`LINUX_UNEXECUTED`. Unlike the earlier unexecuted cases, they are accepted
only on `phpc-8.4.29-linux-aarch64-v2`, the SDK that reported them:

| Path | Outcome | Reason |
| --- | --- | --- |
| `Zend/tests/traits/constant_016.phpt` | unsupported | INI `variables_order` is outside the embedded runtime profile |
| `ext/dom/tests/gh17145.phpt` | skip | SKIPIF requires libxml 2.13.0 or later |
| `ext/standard/tests/password/password_get_info_argon2.phpt` | skip | SKIPIF finds no Argon2 support |
| `ext/standard/tests/password/password_hash_error_argon2.phpt` | skip | SKIPIF finds no Argon2 support |

The #453 artifact publishes no reason text. Each reason string was rebuilt
from the release PHPT and the driver. It then reproduced the `row_sha256`
that #453 published, which hashes the complete driver row. The macOS
reports printed the same text. That proves what the driver reported. The
cause behind each skip, an older libxml and a PHP build without Argon2 on
both runners, is inferred from the SKIPIF code. A skip that runs instead
must pass strictly. None of these cases earns credit. The #453 probe and
the macOS preflight check acceptance without that SDK, so these four rows
stay unexpected there, and the probe's frozen #450 counts still hold.

Since #470 the second batches that hold these 32 paths are registered.
Earlier reports contain none of them, so their outcomes and scores do not
change. [`test_exceptions.py`](../ci/test_exceptions.py) runs offline and
checks the pins, the reasons against the published row hashes, the
driver's trace field, the gate, the merge, the certificate, the targeted
check and negative controls, including genuine trace fixes and tampered
trace evidence. To check the pins against the private evidence, point
`PHPC_EXCEPTION_EVIDENCE` at a directory with the #453 `second-batches.json`
and a checkout of the `php-8.4.29` tag under `php-src/`, and
`PHPC_TRACE_EVIDENCE` at the #463 `second-batches.json`. Without them,
those tests report themselves as skipped.

A successful pack alone earns no credit. The importer relies on the
[driver](../phpt.py) recording VM PASS only after `exec` returns and matches
stock. It uses driver diagnostics conservatively to distinguish comparison
failures from harness errors. The `sdk-full` profile measures agreement
across run, VM execution and linked embedded execution on one SDK.

## Registered second batches

Since #470 the registry holds 72 selections: the 60 of the
[sixty-report snapshot](#sixty-report-snapshot) and the twelve
[second batches](candidates/README.md#second-batches). They cover 9,580
distinct PHP 8.4.29 paths. The other 12,140 paths stay unmeasured and in
the denominator. The second batches add 1,507 paths, disjoint from each
other and from the 8,073 earlier paths. Every earlier path keeps its owner.
Each batch keeps its original scope's first-match rule.

| Batch | Cases | Scope |
| --- | ---: | --- |
| [zend-bugs-low-2](../shards/zend-bugs-low-2/README.md) | 160 | `zend-bugs-low` |
| [zend-bugs-high-2](../shards/zend-bugs-high-2/README.md) | 160 | `zend-bugs-high` |
| [array-extra-2](../shards/array-extra-2/README.md) | 123 | `array-extra` |
| [zend-direct-f-z-2](../shards/zend-direct-f-z-2/README.md) | 160 | `zend-direct-f-z` |
| [zend-type-declarations-2](../shards/zend-type-declarations-2/README.md) | 143 | `zend-type-declarations` |
| [zend-features-a-m-2](../shards/zend-features-a-m-2/README.md) | 160 | `zend-features-a-m` |
| [zend-features-n-z-2](../shards/zend-features-n-z-2/README.md) | 160 | `zend-features-n-z` |
| [standard-values-2](../shards/standard-values-2/README.md) | 48 | `standard-values` |
| [date-extra-2](../shards/date-extra-2/README.md) | 44 | `date-extra` |
| [spl-extra-2](../shards/spl-extra-2/README.md) | 29 | `spl-extra` |
| [dom-extra-2](../shards/dom-extra-2/README.md) | 160 | `dom-extra` |
| [core-extensions-2](../shards/core-extensions-2/README.md) | 160 | `core-extensions` |
| Total | 1,507 | |

The [full Linux census](https://github.com/nWidart/phpc/actions/runs/50618305534)
certified **8,731 strict matches out of 21,720 PHP 8.4.29 tests (40.198%)**
across all 72 selections at revision `689127725e18514f96c1ed70bf07851709516e98`
with SDK `phpc-8.4.29-linux-aarch64-v2`. Only rows where run, VM and
embedded all match stock output and exit status earn credit. See the
[verification paths](reachability/README.md) and
[reproduction steps](../ci/README.md#reproduce-the-release-census).

The batches keep every reviewed exception, each with zero credit and
accepted only with its exact Linux evidence:

- 257 [refusals](#reviewed-second-batch-refusals) stay `harness_error`.
- 28 [expectation-only comparisons](#reviewed-second-batch-expectation-only-and-unexecuted-cases),
  five of them [truncated traces](#truncated-traces), stay
  `expectation_only`.
- 20 [known Linux failures](#known-linux-comparison-failures) stay
  `comparison_failure`.
- Three skips and one unsupported case stay unexecuted.
- `ext/spl/tests/gh10519.phpt` stays an [upstream XFAIL](#upstream-xfail-cases).
- Three [unseeded transcripts](#unseeded-transcripts) stay
  `diagnostic_only`.

The [second-batch probe](../ci/second-batches.md) in #469 ran all 1,507
paths on revision `5a8370e3b0c2290ed2e7abf596d6c319834ce7b7` and found
exactly these 313 exception rows, each with its reviewed evidence. That
run is diagnostic evidence. It confers no credit and certifies nothing.

## PHP 8.4.29 frozen result

### Sixty-report snapshot

On 2026-12-19 the frozen macOS arm64 build matched **7,536 of 21,720
release paths (34.696133%)** across all three modes. That clears the
6,516-match threshold for 30% by 1,020 tests on this build. Tested
agreement was **7,536 of 7,590 (99.288538%)**. Another 13,647 paths remain
unmeasured. This is local macOS evidence only. The
[Linux census](../ci/README.md#reproduce-the-release-census) must verify the
current compiler independently before any Linux claim.

The 19 additions are the [candidate scopes](candidates/README.md#scopes)
of the same names. The registry requires every pin to stay in its scope.
They add 2,851 cases that are disjoint from each other and from the 41
earlier selections.

| Selection | Distinct paths | Strict passes | Expectation only | Failed before VM and embedded execution | Skipped or unsupported |
| --- | ---: | ---: | ---: | ---: | ---: |
| [First 41](#forty-one-report-snapshot) | 5,222 | 4,882 | 21 | 319 | 0 |
| [zend-bugs-low](../shards/zend-bugs-low/README.md) | 160 | 159 | 1 | 0 | 0 |
| [zend-bugs-high](../shards/zend-bugs-high/README.md) | 160 | 144 | 4 | 12 | 0 |
| [array-extra](../shards/array-extra/README.md) | 160 | 160 | 0 | 0 | 0 |
| [strings-extra](../shards/strings-extra/README.md) | 143 | 141 | 1 | 1 | 0 |
| [zend-gh-issues](../shards/zend-gh-issues/README.md) | 160 | 150 | 3 | 7 | 0 |
| [zend-direct-a-e](../shards/zend-direct-a-e/README.md) | 160 | 127 | 3 | 30 | 0 |
| [zend-direct-f-z](../shards/zend-direct-f-z/README.md) | 160 | 123 | 3 | 34 | 0 |
| [zend-type-declarations](../shards/zend-type-declarations/README.md) | 157 | 135 | 0 | 22 | 0 |
| [zend-features-a-m](../shards/zend-features-a-m/README.md) | 147 | 125 | 11 | 11 | 0 |
| [zend-features-n-z](../shards/zend-features-n-z/README.md) | 154 | 125 | 0 | 29 | 0 |
| [php-language](../shards/php-language/README.md) | 157 | 155 | 2 | 0 | 0 |
| [standard-general](../shards/standard-general/README.md) | 98 | 96 | 2 | 0 | 0 |
| [standard-values](../shards/standard-values/README.md) | 160 | 157 | 0 | 1 | 2 |
| [date-extra](../shards/date-extra/README.md) | 132 | 131 | 0 | 1 | 0 |
| [spl-extra](../shards/spl-extra/README.md) | 160 | 157 | 3 | 0 | 0 |
| [dom-extra](../shards/dom-extra/README.md) | 160 | 160 | 0 | 0 | 0 |
| [mbstring-values](../shards/mbstring-values/README.md) | 147 | 143 | 0 | 3 | 1 |
| [core-extensions](../shards/core-extensions/README.md) | 138 | 132 | 0 | 1 | 5 |
| [xml-family](../shards/xml-family/README.md) | 138 | 134 | 0 | 1 | 3 |
| All 60 reports | 8,073 | 7,536 | 54 | 472 | 11 |

Each report used the 41-report compiler, SDK and settings. All 2,851
added cases matched stock in `phpc run`, except the 11 cases that never ran.
The incomplete comparisons and differences break down as follows:

- 147 cases reproduced the stock compile diagnostic during VM packing and
  failed to link. Neither target executed.
- Five valid scripts are not UTF-8. Source-free builds refuse them by policy.
- `ext/simplexml/tests/012.phpt` reads variables before `__halt_compiler()`.
  Both targets refused its payload.
- The 33 expectation-only cases print a staged path, or a value containing
  one, with a different byte count or trace truncation in the compiled
  targets.
- Seven cases set INI outside the runtime profile and were unsupported. Four
  SKIPIF checks skipped on this host's libraries.

None of these earns credit. The [CI gate](../ci/README.md#reproduce-the-release-census)
lists the exact shape accepted for each.

The original `strings-extra` report recorded one more harness error. After
the [EXPECTF matcher fix](https://github.com/nWidart/phpc/pull/373), all
143 unchanged cases ran again on the same compiler and SDK. Only
`sprintf_rope_optimization_001` changed: stock now met its expectation, and
the case became expectation-only. The table counts the rerun.

This build predates [#340](https://github.com/nWidart/phpc/pull/340). It
refused every `__halt_compiler()` payload, including `Zend/tests/ns_080.phpt`
in `zend-names`. The current compiler omits payloads that the code before
the halt cannot read, so CI requires `ns_080` to pass. The simplexml case
must show the new refusal. Both rows will differ from this snapshot on any
build that includes #340.

### Forty-one-report snapshot

On 2026-12-19 the frozen macOS arm64 build matched **4,882 of 21,720
release paths (22.476980%)** across all three modes.
That clears the 4,344-match threshold by 538 tests. Tested agreement
was **4,882 of 4,903 (99.571691%)**.
Another 16,498 paths remain unmeasured. This measures strict agreement
on reviewed release tests. It cannot estimate support for untested
features or the proportion of code compiled natively.

| Selection | Distinct paths | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| [First 26](#twenty-six-report-snapshot) | 3,132 | 3,008 | 19 | 105 |
| [array-transforms](../shards/array-transforms/README.md) | 160 | 160 | 0 | 0 |
| [class-semantics](../shards/class-semantics/README.md) | 148 | 119 | 0 | 29 |
| [date-arithmetic](../shards/date-arithmetic/README.md) | 124 | 124 | 0 | 0 |
| [dom-nodes](../shards/dom-nodes/README.md) | 140 | 140 | 0 | 0 |
| [language-values](../shards/language-values/README.md) | 140 | 128 | 0 | 12 |
| [lazy-objects](../shards/lazy-objects/README.md) | 142 | 142 | 0 | 0 |
| [property-hooks](../shards/property-hooks/README.md) | 147 | 89 | 0 | 58 |
| [reflection-api](../shards/reflection-api/README.md) | 136 | 136 | 0 | 0 |
| [spl-iterators](../shards/spl-iterators/README.md) | 142 | 142 | 0 | 0 |
| [sqlite-values](../shards/sqlite-values/README.md) | 74 | 74 | 0 | 0 |
| [string-formats](../shards/string-formats/README.md) | 148 | 148 | 0 | 0 |
| [trait-composition](../shards/trait-composition/README.md) | 151 | 137 | 0 | 14 |
| [zend-dimensions](../shards/zend-dimensions/README.md) | 145 | 123 | 0 | 22 |
| [zend-invocation](../shards/zend-invocation/README.md) | 148 | 99 | 2 | 47 |
| [zend-names](../shards/zend-names/README.md) | 145 | 113 | 0 | 32 |
| All 41 reports | 5,222 | 4,882 | 21 | 319 |

The [frozen import](#reproduce-the-frozen-import) covers 5,230 rows.
The eight upstream and stdlib overlaps still count once. The additional
2,090 cases are disjoint from each other and all earlier paths. All
matched stock in `phpc run`. The two closure dumps in `zend-invocation`
satisfied their expectations but printed different string lengths after
relocation. Both remain strict failures. The
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308)
will check each reported length against the actual bytes.

The original [string formatting report](../shards/string-formats/README.md)
recorded 146 matches. Two stock expectations failed before any candidate
ran. After the [matcher correction](https://github.com/nWidart/phpc/issues/304)
for literal percent pairs and a control byte, all 148 unchanged cases ran
again on the same compiler and SDK. Only those two results changed.
The table counts the complete rerun once and preserves the original
4,880-match result separately.

Of the 214 new incomplete comparisons, 213 reproduced the stock
diagnostic during VM packing and failed to link. The
[diagnostic follow-up](https://github.com/nWidart/phpc/issues/309)
will compare full link output beyond the CI previews. On the remaining case,
`Zend/tests/ns_080.phpt`, stock printed `hi` and exited successfully.
Both source-free builds explicitly rejected the trailing
[`__halt_compiler()` payload](https://github.com/nWidart/phpc/issues/298).
No incomplete case earns credit. The distributed Linux check evaluates
the current compiler separately.

### Twenty-six-report snapshot

On 2026-12-19 the frozen macOS arm64 build matched **3,008 of 21,720
release paths (13.848987%)**, 836 above the 10% checkpoint of 2,172.
Tested agreement was **3,008 of 3,027 (99.372316%)**. Another 18,588
paths remain unmeasured. This is a reviewed sample. It cannot predict
agreement on the remaining paths or establish native execution.

| Selection | Distinct paths | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| [First twelve](#twelve-report-snapshot) | 1,208 | 1,129 | 10 | 69 |
| [array-functions](../shards/array-functions/README.md) | 139 | 139 | 0 | 0 |
| [dom-modern](../shards/dom-modern/README.md) | 145 | 145 | 0 | 0 |
| [json-filter](../shards/json-filter/README.md) | 150 | 149 | 1 | 0 |
| [object-serialization](../shards/object-serialization/README.md) | 87 | 87 | 0 | 0 |
| [reflection-members](../shards/reflection-members/README.md) | 125 | 121 | 4 | 0 |
| [regular-expressions](../shards/regular-expressions/README.md) | 136 | 136 | 0 | 0 |
| [simple-xml](../shards/simple-xml/README.md) | 140 | 139 | 0 | 1 |
| [spl-interfaces](../shards/spl-interfaces/README.md) | 120 | 120 | 0 | 0 |
| [string-functions](../shards/string-functions/README.md) | 153 | 153 | 0 | 0 |
| [unicode-text](../shards/unicode-text/README.md) | 146 | 146 | 0 | 0 |
| [zend-enums](../shards/zend-enums/README.md) | 144 | 123 | 0 | 21 |
| [zend-exceptions](../shards/zend-exceptions/README.md) | 135 | 124 | 0 | 11 |
| [zend-generators](../shards/zend-generators/README.md) | 156 | 152 | 1 | 3 |
| [zend-types](../shards/zend-types/README.md) | 148 | 145 | 3 | 0 |
| All 26 reports | 3,132 | 3,008 | 19 | 105 |

The [frozen import](#reproduce-the-frozen-import) verified all 3,140 rows.
Upstream retains the eight paths it shares with stdlib. The 1,924 new
paths are disjoint from each other and all earlier selections. Their
individual reports describe selection rules and exclusions at measurement
time. Registration keeps every failure.

On all 3,132 paths `phpc run` matched stock. VM and embedded each completed
3,027 comparisons. Nine new differences involve printed string lengths
in JSON exception, closure or reflection dumps. Both targets still met the
PHPT expectations. The other 36 new failures reproduced stock diagnostics
during packing and failed to link. Neither group earns strict credit.
The [Linux gate](../ci/README.md) measures each candidate independently.

### Twelve-report snapshot

On 2026-12-19 the frozen macOS arm64 build reached **1,129 strict matches
out of 21,720 release paths (5.197974% verified coverage)**. This exceeds
the 5% target of 1,086 by 43 matches. Tested agreement was
**1,129 of 1,139 (99.122037%)**. Another 20,512 paths remain unmeasured.

| Selection | Distinct paths | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| [First six reports](#six-report-snapshot) | 546 | 506 | 8 | 32 |
| [Date values](../shards/date-values/README.md) | 86 | 86 | 0 | 0 |
| [Language and classes](../shards/language-classes/README.md) | 149 | 112 | 1 | 36 |
| [Reflection symbols](../shards/reflection-symbols/README.md) | 103 | 102 | 1 | 0 |
| [SPL collections](../shards/spl-collections/README.md) | 150 | 150 | 0 | 0 |
| [Standard math](../shards/standard-math/README.md) | 57 | 57 | 0 | 0 |
| [BCMath values](../shards/bcmath-values/README.md) | 117 | 116 | 0 | 1 |
| All twelve reports | 1,208 | 1,129 | 10 | 69 |

All 1,216 rows matched the pinned paths and hashes. The eight paths shared
by upstream and stdlib had identical rows. The new selections added 662
distinct paths and 623 strict passes. The [ledger](../ledger/README.md)
reproduced the census with no ownership conflicts. All four imports used
the [same build](#reproduce-the-frozen-import), with external provenance
for the two original reports.

`phpc run` matched all 1,208 paths. VM and embedded each completed 1,139
comparisons. All ten differences satisfied the upstream expectations.
The 69 pack and link failures count as `harness_error` and stay outside
tested agreement. There were no skips, unsupported cases or other failures.

#### Focused checks on the six additions

The 36 [class cases](../shards/language-classes/README.md#compile-rejections)
and BCMath's `number/class_extends_error.phpt` were checked again offline.
For each pinned FILE section, stock PHP met EXPECTF and exited 255. Lint
rejected the same source with the same diagnostic and its parsing summary.
Run, pack and embedded link each matched the full stock exit, stdout and
stderr. The two parse errors were `constants_error_006` and
`constants_error_007`. The other 35 were fatal errors. Neither pack nor
link produced an artifact.

For `tests/classes/constants_basic_001.phpt` and
`ext/reflection/tests/ReflectionFunction_getFileName.002.phpt`, the controls
used two temporary directories of different lengths, one with spaces.
Physical VM execution matched stock at both locations. Both virtual targets
printed 33 bytes for the class filename and 48 for the Reflection filename
under `/__phpc__/`. Rendering each EXPECTF with the
actual path, byte count and fixed line numbers reproduced the complete
output in each mode. The class case exited 255 and Reflection exited 0.
Both remain strict failures. These focused checks add no rows or credit.

### Six-report snapshot

On 2026-12-19, six reports gave **506 strict passes in 21,720 release
paths (2.329650% verified coverage)**. Tested agreement was **506 of 514
(98.443580%)**. Another 21,174 paths remain unmeasured.

| Selection | Distinct paths | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| Upstream and stdlib together | 146 | 144 | 2 | 0 |
| Zend calls | 100 | 89 | 5 | 6 |
| Standard arrays | 100 | 99 | 1 | 0 |
| First four reports | 346 | 332 | 8 | 6 |
| Standard strings | 100 | 100 | 0 | 0 |
| Zend objects | 100 | 74 | 0 | 26 |
| All six reports | 546 | 506 | 8 | 32 |

The 200 string and object paths matched the pinned Git blobs. They share
no paths with each other or the earlier 346. Reimporting the original
reports on the same build reproduced both earlier results.

| Reports | Verified coverage | Tested agreement | Unmeasured |
| --- | ---: | ---: | ---: |
| Upstream and stdlib | 144/21,720 (0.662983%) | 144/146 (98.630137%) | 21,574 |
| With calls and arrays | 332/21,720 (1.528545%) | 332/340 (97.647059%) | 21,374 |

`phpc run` matched all 546. VM and embedded each completed 514 comparisons.
The eight expectation-only differences count as tested but earn no strict
passes. Eleven object cases reproduced stock exit 255 after execution in
both targets and count as strict passes. There were no other completed
differences, skips or unsupported cases.

### Cases without VM or embedded execution

On each of these 32 paths VM packing matched the stock diagnostic and
embedded linking failed. Both steps exited 255. Neither target executed.
The census counts each path once as `harness_error` and excludes it from
tested agreement. The [ledger](../ledger/README.md) records the matching
diagnostic in the VM view only.

For each suffix, prepend `Zend/tests/` and the listed prefix, then append
`.phpt`. The first three rows belong to Zend calls and the rest to Zend objects.

| Path prefix | Suffixes |
| --- | --- |
| `arg_unpack/` | `positional_arg_after_unpack_error` |
| `named_params/` | `attributes_duplicate_named_param`, `attributes_positional_after_named`, `positional_after_named`, `unpack_and_named_2` |
| `variadic/` | `illegal_variadic_override_ref` |
| `ctor_promotion_` | `abstract`, `additional_modifiers`, `callable_type`, `free_function`, `interface`, `not_a_ctor`, `null_default`, `repeated_prop`, `variadic` |
| `property_hooks/` | `backed_invariant`, `get_by_ref_backed`, `set_by_ref`, `set_variadic` |
| `property_hooks/set_value_parameter_type_variance_` | `001`, `002`, `005` |
| `readonly_classes/` | `readonly_class_property3` |
| `readonly_props/` | `promotion_error1` |
| `type_declarations/typed_properties_` | `006`, `007`, `008`, `013`, `014`, `015`, `017`, `025` |

### Reproduce the frozen import

Use the local tag and private files described above. Verify these identities
against trusted build records before importing. Keep evidence for any other
compiler or SDK in a separate snapshot.

| Identity | Value |
| --- | --- |
| php-src commit | `7d70f887545452179c543abf44c97d643498f62d` |
| phpc SHA-256 | `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437` |
| SDK | `phpc-8.4.29-darwin-aarch64-v2` |
| SDK fingerprint including stock runtime | `5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b` |

Only upstream and stdlib have null revisions. Keep their two-report sidecar
and verified census result under `census-verification/` in the private
directory. Use the same verified build record and the sidecar example above
with the following filenames and exact sets of report names. Keep each
earlier sidecar intact.

| Sidecar | Reports to hash |
| --- | --- |
| `census-verification/provenance.json` | `upstream`, `stdlib` |
| `combined-provenance.json` | Both above plus `zend-calls`, `standard-array` |
| `six-provenance.json` | All four above plus `standard-strings`, `zend-objects` |
| `twelve-preflight-provenance.json` | All six above plus `date-values`, `language-classes`, `reflection-symbols`, `spl-collections`, `standard-math`, `bcmath-values` |
| `preflight24-provenance.json` | All twelve above plus the fourteen additions in the [26-report snapshot](#twenty-six-report-snapshot) |
| `fixed45-provenance.json` | All 26 above plus the fifteen additions in the [41-report snapshot](#forty-one-report-snapshot). Hash `string-formats-fixed.json` under `string-formats` and preserve the original report separately. |
| `sixty-provenance.json` | All 41 above plus the nineteen additions in the [60-report snapshot](#sixty-report-snapshot). Hash `strings-extra-rerun.json` under `strings-extra` and preserve the original report separately. |

Run the following in Bash with `repo` and `private` set as above. The
ledger checks identity against the original result and recomputes strict
totals from the rows. Give both original manifests the same owner because
they share eight paths. The pipeline fails on an ownership conflict.

~~~bash
set -eo pipefail
census=compatibility/census
revision=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
reports=(--report upstream "$private/upstream.json" --report stdlib "$private/stdlib.json")
claims=(--claim legacy compatibility/upstream/php-8.4.29.sha256
        --claim legacy compatibility/stdlib/upstream.sha256)

check_snapshot() {
    python3 -B "$census/evidence.py" 8.4.29 "$repo" --profile sdk-full \
        --revision "$revision" --provenance "$private/$1" "${reports[@]}"
    python3 -B compatibility/ledger/ledger.py 8.4.29 "$repo" \
        --trust "$private/census-verification/result.json" --provenance "$private/$1" \
        "${reports[@]}" "${claims[@]}" \
        | python3 -c 'import json, sys; print(json.load(sys.stdin)["totals"]["strict"])'
}

check_snapshot census-verification/provenance.json
for name in zend-calls standard-array standard-strings zend-objects; do
    reports+=(--report "$name" "$private/$name.json")
    claims+=(--claim "$name" "compatibility/shards/$name/php-8.4.29.sha256")
    if [[ $name == standard-array ]]; then
        check_snapshot combined-provenance.json
    fi
done
check_snapshot six-provenance.json
for name in date-values language-classes reflection-symbols spl-collections standard-math bcmath-values; do
    reports+=(--report "$name" "$private/$name.json")
    claims+=(--claim "$name" "compatibility/shards/$name/php-8.4.29.sha256")
done
check_snapshot twelve-preflight-provenance.json
for name in array-functions dom-modern json-filter object-serialization reflection-members \
            regular-expressions simple-xml spl-interfaces string-functions unicode-text \
            zend-enums zend-exceptions zend-generators zend-types; do
    reports+=(--report "$name" "$private/$name.json")
    claims+=(--claim "$name" "compatibility/shards/$name/php-8.4.29.sha256")
done
check_snapshot preflight24-provenance.json
for name in array-transforms class-semantics date-arithmetic dom-nodes language-values \
            lazy-objects property-hooks reflection-api spl-iterators sqlite-values \
            string-formats trait-composition zend-dimensions zend-invocation zend-names; do
    file="$private/$name.json"
    if [[ $name == string-formats ]]; then file="$private/string-formats-fixed.json"; fi
    reports+=(--report "$name" "$file")
    claims+=(--claim "$name" "compatibility/shards/$name/php-8.4.29.sha256")
done
check_snapshot fixed45-provenance.json
for name in zend-bugs-low zend-bugs-high array-extra strings-extra zend-gh-issues \
            zend-direct-a-e zend-direct-f-z zend-type-declarations zend-features-a-m \
            zend-features-n-z php-language standard-general standard-values date-extra \
            spl-extra dom-extra mbstring-values core-extensions xml-family; do
    file="$private/$name.json"
    if [[ $name == strings-extra ]]; then file="$private/strings-extra-rerun.json"; fi
    reports+=(--report "$name" "$file")
    claims+=(--claim "$name" "compatibility/shards/$name/php-8.4.29.sha256")
done
check_snapshot sixty-provenance.json
~~~

Compare each ledger summary with the preceding census counts, verified
coverage and tested agreement. The seven imports use the same release
and SDK identity. Keep Linux results separate from this macOS snapshot.

## Register a reviewed selection

The census reads reports offline. It never searches for new manifests or
executes tests. A shard in the release inventory is a unit of indexing.
A selection is a set of reviewed tests that may span several inventory shards.

1. Reserve new PHP 8.4.29 paths under explicit upstream directories. Review each
   complete PHPT and its prerequisites. Use only self-contained cases covered
   by the current driver schema. Fixtures need separate support. An XFAIL
   case needs a reviewed entry in `XFAILS`, described under
   [upstream XFAIL cases](#upstream-xfail-cases). A case that prints an
   unseeded value needs a reviewed entry in `UNSEEDED`, described under
   [unseeded transcripts](#unseeded-transcripts).
   A `FILE_EXTERNAL` source needs a reviewed entry in `EXTERNAL_SOURCES` in
   [evidence.py](evidence.py). The entry binds the PHPT hash to one sibling
   `.php` or `.inc` file and its SHA-256. The import rejects a row for that
   PHPT without exactly this `source_sha256`, and any other row with one. It
   also checks the source against the release blob. The
   [reviewed CI gate](../ci/README.md) copies the source only after checking
   the release blob and the checkout bytes. Save the SHA-256 manifest under
   `compatibility/shards/<name>/php-8.4.29.sha256`, with one lowercase digest,
   two spaces and the exact release path per line. Use UTF-8 and LF.
2. Independently compare every pin with the full inventory above. Review
   the selection and its driver settings before adding the name to
   `SELECTIONS` in [evidence.py](evidence.py). Use a `Selection` containing
   the repository manifest path, exact case count, timeout in seconds,
   permitted worker counts, SHA-256 of the entire manifest file and a tuple
   of directory prefixes ending in `/`. For example, `language-classes`
   permits only `tests/lang/` and `tests/classes/`. For `zend-exceptions`,
   require direct files in the listed directories and apply the
   [filename filter](../shards/zend-exceptions/README.md) in `Zend/tests/`.
   A selection named after a [candidate scope](candidates/README.md#scopes)
   uses `scoped()`. It takes the scope's prefixes and requires every pin to
   satisfy the scope's rule in [scopes.py](scopes.py).
   An exact [second batch](candidates/README.md#second-batches) such as
   `zend-bugs-low-2` also uses `scoped()` and inherits its original scope's
   prefixes and rule. Other suffixes own no scope. All twelve second
   batches are registered, so `candidates.py --batch` now rejects each of
   them. A future batch needs its own reviewed name in
   [scopes.py](scopes.py) and the same check before registration.
   Compute the digest with
   `shasum -a 256 "$manifest"`. Never derive this policy from the report.
3. Run the tests below. Import with an extra `--report NAME FILE` pair.
   Include every submitted report in the provenance sidecar when required.
   A changed manifest needs a fresh review. The only cross-release selection
   is the original standard library set.

When importing a new selection, the census checks all registered manifests
against the release, even those without a submitted report. Only the eight
paths shared by the two original manifests may overlap. Only submitted rows
can earn credit. Omitted paths stay unmeasured and the denominator stays
fixed. The CLI lists admitted names in `--help`.

Run the synthetic tests without php-src or PHP.

~~~sh
python3 -B -m unittest discover -s compatibility/census -v
~~~
