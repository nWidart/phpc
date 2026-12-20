# PHP 8.4.29 verification paths

**Result:** All 21,720 tracked PHP 8.4.29 PHPTs have exactly one verification
path. The baseline Linux certificate has 4,882 strict passes (22.476980%)
from its 41 selections. The registry now holds 72 selections. Their other
4,358 paths are `registered-uncertified`: no certificate in the baseline
covers them. The census rules give a rigorous bound: the 318 certified
compile-time rejections can never earn strict credit, so strict coverage
cannot exceed **21,402 (98.535912%)**. Every lower figure below depends on
static heuristics, and is labeled as such. Alternate evidence is reported
beside strict coverage and never completes it.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards), the 72 selections registered in
[evidence.py](../evidence.py) by #470, no pending manifests and the
sanitized [baseline](baseline.json) of Linux certificate
`04c870d183691bcde231366b64d76c37806f5be8`. The
[snapshot](php-8.4.29.reachability) was generated on 2026-12-20 from `main`
at `0796e68593ca1911959303e7c3b43350a0327c39` plus #470. The previous
snapshot, with 41 registered selections and seven pending manifests, is at
[`8f2bcb4`](https://github.com/nWidart/phpc/blob/8f2bcb40f2f874931a929aca6d307b3a34989414/compatibility/census/reachability/README.md).

**Status:** Current. A plan, not evidence. Nothing here changes the census
denominator, the published scores, the registry or the driver. The
baseline predates the 31 later selections. Refresh it from the first
certified Linux census of all 72.

## What this analysis is

The [census](../README.md) counts strict agreement in imported reports. The
[candidate inventory](../candidates/README.md) groups the unmeasured paths
into review scopes. This analysis puts both into one partition and adds the
other evidence the project holds. It answers three questions:

- What evidence exists for each path, and is it strict?
- What bounds strict coverage, and what only suggests a limit?
- Which changes affect the most paths after the registered review batches?

[reachability.py](reachability.py) reads Git objects and repository files
only. It never checks out files, fetches objects, invokes PHP or runs a PHPT
section. A path's class grants no permission to run it.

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

The tests need no php-src checkout. They check the classification rules,
the baseline arithmetic and hash bindings, the partition, robustness to
registry growth and the published snapshot.

## Inputs

The [baseline](baseline.json) holds counts and manifest hashes only. It
contains no rows, provenance or raw reports. Every count also appears in the
public census tables and selection READMEs.

- `certificate.selections` repeats the 41 per-selection rows with the SHA-256
  of each registered manifest. Rows count distinct paths, so `stdlib` omits
  the eight paths it shares with `upstream`. The tool refuses to run if a
  certified selection is missing or its registered manifest hash differs, even
  when the size is the same.
- `certificate.evidence` divides the 340 non-passing certified paths by
  their published follow-up evidence.
- `certificate.compile_signal` calibrates the static signal below.
- `reported` repeats the local macOS results of seven pinned selections from
  their READMEs, with the SHA-256 of each manifest file. A result applies
  only to a byte-identical manifest. A changed or new pending manifest is
  `pending:unreported`. A newly registered selection without baseline rows
  is `registered-uncertified`. All seven are registered now, so no
  reported result applies.

The tool finds pending manifests under `compatibility/shards/` for planning
only. The census never discovers selections.

## Every path

| Path | Paths | Share | Strict credit |
| --- | ---: | ---: | --- |
| `strict-pass` | 4,882 | 22.476980% | Yes |
| `certified-expectation-only` | 21 | 0.096685% | No. 11 relocated filename lengths with exact probes, 9 without, 1 literal ownership probe |
| `certified-harness-error` | 319 | 1.468692% | No. 282 compile rejections with exact transcripts, 36 with previews only, 1 `__halt_compiler()` payload |
| `registered-uncertified` | 4,358 | 20.064457% | Not certified. The 19 scope selections and 12 second batches registered after the baseline |
| `static-ready` | 1,228 | 5.653775% | Not measured |
| `static-review` | 4,411 | 20.308471% | Not measured |
| `static-blocked` | 6,501 | 29.930939% | Not measured |
| Total | 21,720 | 100% | |

The 282 exact compile rejections are the 245 in the
[compile diagnostics probe](../../shards/compile-diagnostics/README.md) and
the 37 [focused class and BCMath checks](../README.md#focused-checks-on-the-six-additions).
The 36 preview-only cases came from the
[26-report snapshot](../README.md#twenty-six-report-snapshot). The 11 probed
relocations are in the [filename length probe](../../shards/path-identity/README.md)
and the focused checks. The literal ownership case has its
[own diagnostic](../../shards/literal-ownership/README.md). The
`registered-uncertified` paths are the 2,851 of the
[sixty-report snapshot](../README.md#sixty-report-snapshot) additions and
the 1,507 of the [second batches](../README.md#registered-second-batches).
Their local and probe results are diagnostic only. They hold reviewed
refusals, compile rejections, failures and unexecuted cases that cannot earn
strict credit, but no certificate in the baseline counts them.

Compared with the previous snapshot, the 1,100 pending paths and 3,258
candidates moved to `registered-uncertified`. Issue 339 also removed 17
`driver-parse` blockers.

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
| `bound` | Strict passes now | 4,882 | 22.476980% | Linux certificate |
| `bound` | Strict maximum | 21,402 | 98.535912% | 318 certified compile rejections and the census rule that a rejection earns no strict credit |
| `reported` | Strict maximum | 21,402 | 98.535912% | No pending manifest has a reported result, so this equals the bound |
| `scenario` | Static blocked paths stay unmeasurable | 14,901 | 68.604972% | Reported maximum less all 6,501 `static-blocked` paths |
| `scenario` | Also apply the compile signal to open paths | 14,817 | 68.218232% | Less 84 expected rejections among 112 flagged `static-ready` and `static-review` paths |
| `scenario` | Compile signal only | 21,307 | 98.098527% | Reported maximum less 95 expected rejections among 127 flagged unmeasured paths |
| `scenario` | Compile signal, without `com_dotnet` | 21,270 | 97.928177% | Also less the 37 `platform` paths |

Only the `bound` rows are rigorous. The scenarios assume every remaining
path passes, so they are optimistic about review paths and depend on static
tiers that can misclassify. They also count all 4,358
`registered-uncertified` paths as possible passes, although their reviewed
exceptions cannot pass. Only a refreshed baseline can remove those.

The compile signal flags a PHPT whose whole expectation consists of
diagnostics ending in a fatal or parse error, other than uncaught exceptions
and resource limits. On the 5,222 certified paths it flagged 424. Those
include 318 of the 319 harness errors. The missed case is the
`__halt_compiler()` payload. The other 106 flagged paths passed, mostly
classes linked at run time. The scenarios scale each flagged count by the
observed precision of 318/424.

No exclusion counts as verification. Compile rejections, SAPI tests,
out-of-profile extensions and Windows-only tests need their own evidence
columns. Report them beside strict coverage and never fold them into it.
An extension or SAPI outside the full SDK requires a different SDK. Its
results form a new profile. Never add percentages across profiles.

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
(155), `sapi:fpm` (145) and `CONFLICTS` (112).

## Roadmap

The 19 first scope selections from #315 to #318, #324 to #335 and #345 to
#347 and the twelve second batches from #441 are registered. They leave
2,735 `static-ready` or `static-review` paths in those scopes. Another
2,904 sit outside every scope. The follow-ups below are independent of
each other. They are ordered by the paths they could affect in the previous
snapshot, which are static estimates. Rows 1, 3, 6 and 7 give current
counts.

| # | Follow-up | Paths | Owner | Strict effect |
| ---: | --- | ---: | --- | --- |
| 1 | Further review passes over the 19 scopes. Twelve second batches took 1,507 paths in #470. Start with `date-extra` (303), `zend-direct-f-z` (267), `dom-extra` (260), `zend-features-a-m` (252) and `zend-bugs-high` (208). | 2,735 | `compatibility/shards/<scope>-<n>/` | Direct |
| 2 | Hermetic filesystem fixtures in the driver: per-case scratch directories, `__DIR__` fixtures and includes that move with the bundle. Then review `ext/standard/tests/file/` (772), `streams/` (156) and `dir/` (73). | 2,328 | `compatibility/phpt.py` | Makes review paths measurable |
| 3 | INI support by family, each checked in run, VM and embedded: OPcache, including `opcache.file_update_protection` (427 alone); Phar (`phar.readonly`, `phar.require_hash`); session; core directives such as `output_handler`, `open_basedir` and `default_charset`. | 1,632 | `compatibility/phpt.py` | Makes blocked paths measurable |
| 4 | New scopes for unscoped SDK suites: `opcache-values` (278), `zlib-iconv-pcre` (244), `sqlite-pdo` (201), `fileinfo-exif-shmop` (119), `session-values` (112). | 954 | `compatibility/shards/` | Direct |
| 5 | Compile rejection evidence: verify the 36 preview-only and 75 pending cases with full transcripts like #351, then report a separate verified count. Use the static signal only to choose cases. | 111 | `compatibility/shards/compile-diagnostics/` | None by design |
| 6 | Driver parity with `run-tests.php`: section header grammar, `CONFLICTS` as a scheduling hint, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST` and external expectations. #339 resolved placeholders. | 177 | `compatibility/phpt.py` | Makes blocked paths measurable |
| 7 | Audit static blockers against SKIPIF logic, such as `bug40236`, before planning around them. | 6,501 | `compatibility/census/candidates/` | Corrects scenarios |
| 8 | Relocated filename lengths: make printed lengths match the physical path, following #308 and #348. Confirm the cause of each pending expectation-only path first. | Up to 32 | compiler | Converts expectation-only paths |
| 9 | A test-extension profile with `zend_test`, measured separately. | 258 | SDK, new profile | Separate profile |
| 10 | A broader library-extension profile, starting with `intl`, `soap`, `gd`, `curl`, `zip` and `gmp`. | 2,586 | SDK, new profile | Separate profile |
| 11 | Service containers for databases, LDAP and SNMP. Separate evidence columns for SAPI and Windows-only tests. | 1,751 | CI | Separate profile or none |

Follow-up 1 needs no tooling and adds strict passes soonest. Follow-ups 2,
3 and 6 change the shared driver. Each needs its own controls for stock and
fallback paths before any selection relies on it. Follow-ups 9 to 11 change
the SDK or environment. Their results belong in new profiles with their own
certificates.

## Limitations

- The tiers, flags and compile signal are static. They cannot see helpers
  loaded at run time, dynamic calls or SKIPIF conditions. Every selection
  still needs manual review.
- The signal's precision comes from certified Zend and language tests.
  Extension tests may differ.
- `reported` rows are local macOS results. Linux certification may differ.
  None applies now, because every reported selection is registered.
- The baseline certifies 41 selections. The other 31 stay
  `registered-uncertified` until a certified census of all 72 refreshes it.
- Scope residuals assume each assigned batch pins 160 cases. Smaller
  batches leave more.
- `test_reachability.py` is not wired into CI. Run it with the census tests.
