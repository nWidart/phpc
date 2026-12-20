# PHP 8.4.29 verification paths

**Result:** All 21,720 tracked PHP 8.4.29 PHPTs have exactly one verification
path. The Linux certificate of all 72 registered selections has 8,731 strict
passes (40.197974%) among 9,580 measured paths. The other 849 measured paths
each have reviewed evidence. 12,140 paths stay unmeasured. The census rules
give a rigorous bound: 722 certified compile rejections and 4 paths the
census never credits cap strict coverage at **20,994 (96.657459%)**. The
next milestone, 10,860 strict matches (50%), needs 2,129 more. Static
estimates put 1,516 of them in 23 proposed scope batches and 737 more in
unscoped SDK suites. Those estimates apply measured pass rates to
unreviewed candidates. They are not evidence. Alternate evidence is reported
beside strict coverage and never completes it.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards), the 72 selections registered in
[evidence.py](../evidence.py) by #471, no pending manifests and the
sanitized [baseline](baseline.json) of the Linux certificate for compiler
revision `689127725e18514f96c1ed70bf07851709516e98` on
`phpc-8.4.29-linux-aarch64-v2`. That revision is the CI merge of #471 into
`0796e68`. Its tree equals `main` at `f172b81`. The census came from
[run 50618305534](https://github.com/nWidart/phpc/actions/runs/50618305534).
The [snapshot](php-8.4.29.reachability) was generated on 2026-12-20 from
`main` at `f172b81c6ab7cb4ae3b6c9341030d1023f0311a0`. The same day the
numbered-batch rule for #474, on top of `main` at `d8acec2`, regenerated it.
Only the `owner` field of the 23 `batch` lines changed, from `no` to `yes`.

**Status:** Current. A plan, not evidence. Nothing here changes the census
denominator, the published scores, the scoring rules, the reviewed
exceptions or the registry.

## Snapshot history

| Snapshot | Certified selections | Strict passes | Strict maximum | Registered, uncertified | Report |
| --- | ---: | ---: | ---: | ---: | --- |
| 72-selection certificate | 72 | 8,731 (40.197974%) | 20,994 (96.657459%) | 0 | This page |
| 41-selection certificate, 72 registered | 41 | 4,882 (22.476980%) | 21,402 (98.535912%) | 4,358 | [`f172b81`](https://github.com/nWidart/phpc/blob/f172b81c6ab7cb4ae3b6c9341030d1023f0311a0/compatibility/census/reachability/README.md) |
| 41-selection certificate, 7 pending | 41 | 4,882 (22.476980%) | 21,402 (98.535912%) | 0 | [`8f2bcb4`](https://github.com/nWidart/phpc/blob/8f2bcb40f2f874931a929aca6d307b3a34989414/compatibility/census/reachability/README.md) |

The earlier rows used Linux certificate
`04c870d183691bcde231366b64d76c37806f5be8`. Their baseline, snapshot and
scenarios stay in Git history at those commits. The strict maximum fell
because the new certificate shows 404 more compile rejections and four
paths that the census never credits. Earlier snapshots counted those paths
as possible passes. Between the two certificates `Zend/tests/ns_080.phpt`
turned from a `__halt_compiler()` refusal into a strict pass (#340). Every
other selection of the 41 kept its outcome counts.

## What this analysis is

The [census](../README.md) counts strict agreement in imported reports. The
[candidate inventory](../candidates/README.md) groups the unmeasured paths
into review scopes. This analysis puts both into one partition and adds the
other evidence the project holds. It answers four questions:

- What evidence exists for each path, and is it strict?
- What bounds strict coverage, and what only suggests a limit?
- How did certified paths of each static class fare?
- Which disjoint batches and harness changes reach the next milestone?

[reachability.py](reachability.py) reads Git objects and repository files
only. It never checks out files, fetches objects, invokes PHP or runs a PHPT
section. A path's class or batch grants no permission to run it.

## Reproduce the snapshot

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Supply a trusted local php-src repository containing the tag and its objects.
Later merges change the registry and the pending manifests, so check out the
commit that last changed the snapshot in a temporary worktree:

~~~sh
reachability=compatibility/census/reachability
repo="$HOME/Sites/php/php-src-8.4.29"
rev=$(git log -1 --format=%H -- "$reachability/php-8.4.29.reachability")
tree=$(mktemp -d)
git worktree add --detach "$tree" "$rev"
python3 -B "$tree/$reachability/reachability.py" "$repo" |
    cmp - "$tree/$reachability/php-8.4.29.reachability"
python3 -B "$tree/$reachability/test_reachability.py"
git worktree remove "$tree"
~~~

Run the same tool from the current checkout to see the present state. It
never compares itself with a frozen file, so registry and manifest changes
do not break it. The `input` lines name every input besides php-src and the
code: a canonical hash of the baseline, a fingerprint of the registry, and
each pending manifest with its file hash and whether a reported result
applies. `input all` hashes these lines. Different `input` lines explain a
difference from the snapshot.

To list the paths of one proposed batch, add `--batch NAME`. The SHA-256 of
that output equals the digest on its `batch` line:

~~~sh
python3 -B "$reachability/reachability.py" "$repo" --batch zend-features-a-m-3 | shasum -a 256
~~~

The tests need no php-src checkout. They check the classification rules,
the baseline arithmetic and hash bindings, the baseline builder, the
partition, the batch proposals, robustness to registry growth and the
published snapshot.

## Inputs

The [baseline](baseline.json) holds counts and manifest hashes only. It
contains no rows, transcripts, reasons, provenance or raw reports.
[baseline.py](baseline.py) builds it from the private `census.json` and
`verified.json` of one certification run. The builder first repeats the
[certification](../../ci/certify.py) and requires the identical
`verified.json`. That checks the revision, the SDK, every owner, every
outcome and every reviewed exception of the 9,580 paths. It then requires
each reviewed exception table to appear in the certificate with its own
outcome, and maps every non-passing path to the exception that accepts it.
A non-passing path without reviewed evidence stops the build.

~~~sh
python3 -B "$reachability/baseline.py" "$repo" census.json verified.json |
    cmp - "$reachability/baseline.json"
~~~

To run the same check in the tests, point `PHPC_REACHABILITY_EVIDENCE` at a
directory holding `census.json`, `verified.json` and a `php-src` checkout of
the tag. Without it, that test reports itself as skipped.

- `certificate.registry` is the registry fingerprint of the certified
  selections. It equals the `input registry` line while the registry is
  unchanged.
- `certificate.selections` holds one row for each of the 72 selections, with
  the SHA-256 of its registered manifest and its nonzero outcomes. Rows count
  distinct paths, so `stdlib` omits the eight paths it shares with
  `upstream`. The tool refuses to run if a certified selection is missing or
  its registered manifest hash differs, even when the size is the same.
- `certificate.evidence` divides each non-passing outcome by the reviewed
  exception that accepts it.
- `certificate.compile_signal` calibrates the static signal below.
- `certificate.calibration` counts certified paths and passes by static
  class. The tool recomputes the classes of the certified paths and refuses
  to run if they differ.
- `reported` holds local results of pending manifests. A result applies only
  to a byte-identical manifest. It is empty now, because no manifest is
  pending.

The tool finds pending manifests under `compatibility/shards/` for planning
only. The census never discovers selections.

## Every path

| Path | Paths | Share | Strict credit |
| --- | ---: | ---: | --- |
| `strict-pass` | 8,731 | 40.197974% | Yes |
| `certified-comparison-failure` | 20 | 0.092081% | No. The 20 [known Linux failures](../README.md#known-linux-comparison-failures) |
| `certified-expectation-only` | 82 | 0.377532% | No. 28 staged path digests, 33 relocated filename lengths, 11 printed value lengths, 2 path lengths, 8 other dumps |
| `certified-xfail` | 1 | 0.004604% | Never. The [upstream XFAIL](../README.md#upstream-xfail-cases) |
| `certified-diagnostic-only` | 3 | 0.013812% | Never. The [unseeded transcripts](../README.md#unseeded-transcripts) |
| `certified-skip`, `certified-unsupported` | 15 | 0.069061% | No. 7 skips and 8 INI refusals in `UNEXECUTED` |
| `certified-harness-error` | 728 | 3.351749% | No. 465 compile rejections, 257 [reviewed refusals](../README.md#reviewed-second-batch-refusals), 5 invalid UTF-8 refusals, 1 `__halt_compiler()` payload |
| `registered-uncertified` | 0 | 0% | |
| `static-ready` | 1,228 | 5.653775% | Not measured |
| `static-review` | 4,411 | 20.308471% | Not measured |
| `static-blocked` | 6,501 | 29.930939% | Not measured |
| Total | 21,720 | 100% | |

The certificate reports 20 known failures, 28 pinned expectation-only
comparisons and 257 refusals, as its `verified.json` records. The other 54
expectation-only paths are the reviewed dumps in
[reviewed.py](../../ci/reviewed.py). Of the 465 compile rejections, 282 have
exact transcripts from the
[compile diagnostics probe](../../shards/compile-diagnostics/README.md) and
the [focused checks](../README.md#focused-checks-on-the-six-additions). The
gate accepts the others by their 300-byte previews. The 257 refusals carry
complete stock and run digests and the driver's full pack and link
comparison.

The five invalid UTF-8 cases and `ext/simplexml/tests/012.phpt` are valid
PHP that stock runs. Source-free builds refuse them, so a compiler change can
turn them into passes. They are not compile rejections.

The unmeasured classes are unchanged from the previous snapshot, because
#471 registered no new paths.

### Static tiers are heuristics

The `static-` classes reuse the [candidate tiers](../candidates/README.md#tiers).
They come from file text alone and can be wrong in either direction. For
example, `Zend/tests/bug40236.phpt` is `static-blocked` by
`extension:readline`, yet its SKIPIF skips when readline **is** loaded. A
`ready` path can likewise fail or skip. Every figure derived from these
tiers is a conditional scenario, not a bound.

The snapshot splits `static-review` by its most environment-dependent flag
and `static-blocked` by its most expensive blocker category.

| Review flag | Paths | Blocker category | Paths |
| --- | ---: | --- | ---: |
| `network` | 407 | `driver-header` | 39 |
| `process` | 727 | `driver-section` | 136 |
| `stdio` | 39 | `driver-parse` | 2 |
| `filesystem` | 1,986 | `env` | 55 |
| `include` | 289 | `ini` | 1,674 |
| `clock` | 36 | `test-extension` | 258 |
| `random` | 38 | `library-extension` | 2,586 |
| `memory` | 126 | `sapi` | 546 |
| sections only | 763 | `service` | 1,168 |
| | | `platform` | 37 |

- `driver-header`: the driver reads `--heredoc--`, `--b--` and similar
  lines inside code as section headers. `run-tests.php` starts a section
  only on `^--([_A-Z]+)--`.
- `driver-section`: `CONFLICTS`, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST`
  and the `*_EXTERNAL` expectations.
- `driver-parse`: malformed headers. Since issue 339 unknown `EXPECTF`
  placeholders are literal text.
- `sapi`: SAPIs other than the CLI and the web request sections `POST`,
  `GET`, `COOKIE`, `EXPECTHEADERS`, `CGI` and `PHPDBG`.
- `service`: database, LDAP, SNMP and IMAP extensions that need a server.
- `platform`: `com_dotnet` by suite or declared requirement.
- `test-extension`: `zend_test`, `dl_test` and the skeleton.
- `library-extension`: every other extension outside the full SDK.

## Bounds, reported limits and scenarios

The snapshot separates three kinds of figure.

| Kind | Figure | Paths | Share | Depends on |
| --- | --- | ---: | ---: | --- |
| `bound` | Strict passes now | 8,731 | 40.197974% | Linux certificate |
| `bound` | Strict maximum | 20,994 | 96.657459% | 722 certified compile rejections, 1 upstream XFAIL and 3 unseeded diagnostics, which the census never credits |
| `reported` | Strict maximum | 20,994 | 96.657459% | No pending manifest, so this equals the bound |
| `scenario` | Static blocked paths stay unmeasurable | 14,493 | 66.726519% | Reported maximum less all 6,501 `static-blocked` paths |
| `scenario` | Also apply the compile signal to open paths | 14,406 | 66.325967% | Less 87 expected rejections among 112 flagged `static-ready` and `static-review` paths |
| `scenario` | Compile signal only | 20,896 | 96.206262% | Reported maximum less 98 expected rejections among 127 flagged unmeasured paths |
| `scenario` | Compile signal, without `com_dotnet` | 20,859 | 96.035912% | Also less the 37 `platform` paths |

Only the `bound` rows are rigorous. The 722 compile rejections are the 465
reviewed rejections and the 257 reviewed refusals: stock PHP rejects each
program at compile time, so no VM program can run. The scenarios assume
every remaining path passes, so they are optimistic about review paths and
depend on static tiers that can misclassify.

The compile signal flags a PHPT whose whole expectation consists of
diagnostics ending in a fatal or parse error, other than uncaught exceptions
and resource limits. On the 9,580 certified paths it flagged 934. Those
include all 722 compile rejections. The other 212 flagged paths passed,
mostly classes linked at run time. The scenarios scale each flagged count
by the observed precision of 722/934.

No exclusion counts as verification. Compile rejections, SAPI tests,
out-of-profile extensions and Windows-only tests need their own evidence
columns. Report them beside strict coverage and never fold them into it.
An extension or SAPI outside the full SDK requires a different SDK. Its
results form a new profile. Never add percentages across profiles.

## Measured pass rates by static class

The `calibration` lines are measurements: certified paths of each static
class and how many passed strictly. All 9,580 certified paths are `ready`
or `review`.

| Class | Certified | Strict passes | Rate |
| --- | ---: | ---: | ---: |
| `ready` | 7,840 | 7,763 | 99.017857% |
| `ready`, compile signal | 926 | 211 | 22.786177% |
| `review`, sections only | 449 | 431 | 95.991091% |
| `review`, `random` | 64 | 61 | 95.312500% |
| `review`, `filesystem` | 63 | 35 | 55.555556% |
| `review`, `network` | 148 | 147 | 99.324324% |
| `review`, `process` | 47 | 47 | 100% |
| `review`, other flags | 35 | 35 | 100% |
| `review`, compile signal | 8 | 1 | 12.5% |

These rates flatter the remaining candidates. Reviewers took the shortest
self-contained programs first and deferred hard cases, so the certified
`review` paths are not a random sample. Every estimate below applies the
pooled rates, 99.0% for `ready` and 93.8% for `review` without the signal,
to unreviewed candidates. Treat them as upper estimates.

## Static unlock order

Each `static-blocked` path belongs to its most expensive category. Removing
the categories from cheapest to most expensive would make paths reviewable
in this order, if the static reasons are right. `Sole` counts paths blocked
by that category alone.

| Category | Primary | Sole | Cumulative |
| --- | ---: | ---: | ---: |
| `driver-header` | 39 | 39 | 39 |
| `driver-section` | 136 | 136 | 175 |
| `driver-parse` | 2 | 2 | 177 |
| `env` | 55 | 55 | 232 |
| `ini` | 1,674 | 1,632 | 1,906 |
| `test-extension` | 258 | 183 | 2,164 |
| `library-extension` | 2,586 | 2,140 | 4,750 |
| `sapi` | 546 | 301 | 5,296 |
| `service` | 1,168 | 1,041 | 6,464 |
| `platform` | 37 | 34 | 6,501 |

The snapshot lists every single-reason blocker. The largest are
`extension:intl` (578), `extension:mysqli` (449),
`opcache.file_update_protection` (427), `extension:soap` (361),
`extension:gd` (335), `extension:zend_test` (178), `phar.readonly` (178),
`extension:pdo_mysql` (167), `extension:curl` (165), `phar.require_hash`
(155), `sapi:fpm` (145) and `extension:zip` (128).

## Plan to 10,860 strict matches

The milestone needs 2,129 strict matches beyond the certificate. Three
sources can supply them. Only a later certified census can confirm any of
them.

| Source | Paths | Static estimate | Needs |
| --- | ---: | ---: | --- |
| 23 proposed scope batches | 1,585 | 1,516 | Harness change 1 |
| Eligible candidates in unscoped SDK suites | 788 | 737 | Harness change 2 |
| Certified non-passes a fix could turn | 123 | Not estimated | Compiler, driver or SDK changes |

The first two rows together estimate 2,253. That clears the milestone by
only 124 at optimistic rates, so plan for some of the third row or for
filesystem review as well.

### Proposed batches

A batch takes only eligible candidates: `ready`, or `review` without the
compile signal and without the `network`, `process`, `stdio` or
`filesystem` flag. Those flags need hermetic fixtures or another runtime
first. Flagged compile rejections earn no credit and each needs its own
reviewed exception, so the batches leave the 112 open flagged paths out.
Within a scope, batches take `ready` paths first, then review paths with
only sections, then `memory`, `random`, `clock` and `include`, each by path.
Each batch holds at most 160 paths. Every batch comes from one scope pool,
and the pools partition the candidates, so the batches are disjoint. The
`batch` lines give the SHA-256 of each path list.

| Wave | Batch | Paths | Ready | Review | Estimate |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `zend-features-a-m-3` | 160 | 160 | 0 | 158 |
| 1 | `zend-bugs-high-3` | 160 | 150 | 10 | 157 |
| 1 | `zend-direct-f-z-3` | 160 | 86 | 74 | 154 |
| 1 | `date-extra-3` | 160 | 59 | 101 | 153 |
| 2 | `date-extra-4` | 127 | 0 | 127 | 119 |
| 2 | `dom-extra-3` | 76 | 50 | 26 | 73 |
| 2 | `strings-extra-2` | 75 | 9 | 66 | 70 |
| 2 | `zend-features-n-z-3` | 66 | 55 | 11 | 64 |
| 2 | `mbstring-values-2` | 64 | 19 | 45 | 61 |
| 2 | `zend-direct-f-z-4` | 64 | 0 | 64 | 60 |
| 2 | `zend-direct-a-e-2` | 62 | 31 | 31 | 59 |
| 2 | `array-extra-3` | 59 | 20 | 39 | 56 |
| 2 | `php-language-2` | 54 | 13 | 41 | 51 |
| 2 | `zend-features-a-m-4` | 51 | 21 | 30 | 48 |
| 2 | `core-extensions-3` | 50 | 20 | 30 | 47 |
| 2 | `zend-bugs-low-3` | 47 | 34 | 13 | 45 |
| 3 | `standard-values-3` | 36 | 15 | 21 | 34 |
| 3 | `standard-general-2` | 32 | 9 | 23 | 30 |
| 3 | `spl-extra-3` | 27 | 16 | 11 | 26 |
| 3 | `zend-type-declarations-3` | 17 | 3 | 14 | 16 |
| 3 | `zend-gh-issues-2` | 13 | 8 | 5 | 12 |
| 3 | `xml-family-2` | 13 | 5 | 8 | 12 |
| 3 | `zend-bugs-high-4` | 12 | 0 | 12 | 11 |
| | Total | 1,585 | 783 | 802 | 1,516 |

Wave 1 holds 640 paths, 455 of them `ready`, for an estimated 622 matches.
Each batch still needs the full manual review of every executable section
that the earlier batches received. A reviewer may defer paths, so a
registered batch can be smaller than its proposal. Recompute the proposals
after each registration.

The eligible candidates outside every scope are mostly in `ext/opcache`
(266, estimate 254), `ext/session` (98, 92), `ext/openssl` (54, 52),
`ext/pcre` (41, 39), `ext/zlib` (40, 39), `sapi/cli` (40, 37), `ext/iconv`
(37, 35) and `ext/standard/tests/file` (36, 34). The `unscoped` lines list
every directory.

### Harness changes

| # | Change | Owner | Effect |
| ---: | --- | --- | --- |
| 1 | Done for #474. Every scope owns canonical numbered batches `<scope>-<n>` with n of 2 or more, under the same first-match check, and `candidates.py --batch` and the preflight accept them. Each `batch` line now shows `owner yes`. | `compatibility/census/scopes.py` | Unblocks all proposed batches |
| 2 | Add scopes after `xml-family` for the unscoped SDK suites, for example `opcache-values`, `session-values`, `openssl-values` and `pcre-iconv-zlib`. Appending keeps every earlier pool and owner unchanged. | `compatibility/census/scopes.py` | Unblocks 788 eligible candidates |
| 3 | Compiler fixes for certified non-passes: printed lengths of relocated filenames and values (54 dumps), staged paths (28), the script reads behind the 20 known failures, and source-free refusals of invalid UTF-8 (5) and `__halt_compiler()` payloads (1). A fix must still produce a strict pass with complete digests where the gate requires them. | compiler | Up to 108 strict passes on measured paths |
| 4 | Hermetic filesystem fixtures in the driver: per-case scratch directories, `__DIR__` fixtures and includes that move with the bundle. Certified `filesystem` review paths passed at 55.6%. | `compatibility/phpt.py` | Makes 1,986 review paths plannable |
| 5 | INI support by family, checked in run, VM and embedded: OPcache, Phar, session and core directives. Eight certified paths are INI refusals. | `compatibility/phpt.py` | Makes 1,632 blocked paths reviewable |
| 6 | Driver parity with `run-tests.php`: section header grammar, `CONFLICTS`, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST` and external expectations. | `compatibility/phpt.py` | Makes 177 blocked paths reviewable |
| 7 | Audit static blockers against SKIPIF logic, such as `bug40236`, before planning around them. | `compatibility/census/candidates/` | Corrects scenarios |
| 8 | Profiles for `zend_test`, other library extensions, services, SAPIs and Windows. | SDK, CI | Separate profiles, never strict credit here |

Changes 1 and 2 touch the registry's ownership rule, so each needs its own
reviewed PR. The change for #474 made change 1 and altered only the
`owner` field of the `batch` lines. Changes 4 to 6 change the shared driver
and need controls for stock and fallback paths before any selection relies
on them. Results of change 8 belong in new profiles with their own
certificates.

The recommended next step is `zend-features-a-m-3`: 160 `ready` Zend
language tests without the compile signal, estimated at 158 matches. Its
path list and a [pool check](../candidates/README.md#proposed-third-batch-of-zend-features-a-m)
of those paths were verified against the release.

## Limitations

- The tiers, flags, compile signal and batch eligibility are static. They
  cannot see helpers loaded at run time, dynamic calls or SKIPIF
  conditions. Every batch still needs manual review.
- The calibration rates come from selections that reviewers chose. They
  overstate what the remaining candidates will give.
- The baseline describes one Linux ARM64 SDK. Another SDK or platform may
  differ.
- The exact-transcript split of compile rejections comes from the probes
  and focused checks cited above, not from the baseline.
- `reported` rows would be local macOS results. None applies now.
- `test_reachability.py` is not wired into CI. Run it with the census tests.
