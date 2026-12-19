# PHP 8.4.29 verification paths

**Result:** All 21,720 tracked PHP 8.4.29 PHPTs have exactly one verification
path. The Linux certificate has 4,882 strict passes (22.476980%). The census
rules give a rigorous bound: the 318 certified compile-time rejections can
never earn strict credit, so strict coverage cannot exceed **21,402
(98.535912%)**. Every lower figure below depends on uncertified local reports
or on static heuristics, and is labeled as such. Alternate evidence is
reported beside strict coverage and never completes it.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards), the 41 selections registered in
[evidence.py](../evidence.py) at `7339e8f`, seven pinned manifests awaiting
registration and the sanitized [baseline](baseline.json) of Linux certificate
`04c870d183691bcde231366b64d76c37806f5be8`. The
[snapshot](php-8.4.29.reachability) was generated on 2026-12-19 from `main`
at `83d995498afc1a9a9d89d951c20a607d1548589a` plus this directory.

**Status:** Current. A plan, not evidence. Nothing here changes the census
denominator, the published scores, the registry or the driver.

## What this analysis is

The [census](../README.md) counts strict agreement in imported reports. The
[candidate inventory](../candidates/README.md) groups the unmeasured paths
into review scopes. This analysis puts both into one partition and adds the
other evidence the project holds. It answers three questions:

- What evidence exists for each path, and is it strict?
- What bounds strict coverage, and what only suggests a limit?
- Which changes affect the most paths after the 19 assigned review batches?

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
  is `registered-uncertified`.

The tool finds pending manifests under `compatibility/shards/` for planning
only. The census never discovers selections.

## Every path

| Path | Paths | Share | Strict credit |
| --- | ---: | ---: | --- |
| `strict-pass` | 4,882 | 22.476980% | Yes |
| `certified-expectation-only` | 21 | 0.096685% | No. 11 relocated filename lengths with exact probes, 9 without, 1 literal ownership probe |
| `certified-harness-error` | 319 | 1.468692% | No. 282 compile rejections with exact transcripts, 36 with previews only, 1 `__halt_compiler()` payload |
| `pending` | 1,100 | 5.064457% | No. Local results: 1,008 strict passes, 12 expectation only, 75 compile rejections, 5 driver refusals |
| `static-ready` | 3,916 | 18.029466% | Not measured |
| `static-review` | 4,964 | 22.854512% | Not measured |
| `static-blocked` | 6,518 | 30.009208% | Not measured |
| Total | 21,720 | 100% | |

The 282 exact compile rejections are the 245 in the
[compile diagnostics probe](../../shards/compile-diagnostics/README.md) and
the 37 [focused class and BCMath checks](../README.md#focused-checks-on-the-six-additions).
The 36 preview-only cases came from the
[26-report snapshot](../README.md#twenty-six-report-snapshot). The 11 probed
relocations are in the [filename length probe](../../shards/path-identity/README.md)
and the focused checks. The literal ownership case has its
[own diagnostic](../../shards/literal-ownership/README.md). The pending
results are in the READMEs of `zend-bugs-low`, `zend-bugs-high`,
`strings-extra`, `array-extra`, `zend-gh-issues`, `zend-direct-f-z` and
`zend-type-declarations` under [shards](../../shards/).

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
| `network` | 497 | `driver-header` | 39 |
| `process` | 740 | `driver-section` | 136 |
| `stdio` | 50 | `driver-parse` | 19 |
| `filesystem` | 2,031 | `env` | 55 |
| `include` | 297 | `ini` | 1,674 |
| `clock` | 43 | `test-extension` | 258 |
| `random` | 99 | `library-extension` | 2,586 |
| `memory` | 131 | `sapi` | 546 |
| sections only | 1,076 | `service` | 1,168 |
| | | `platform` | 37 |

- `driver-header`: the driver reads `--heredoc--`, `--b--` and similar
  lines inside code as section headers. `run-tests.php` starts a section
  only on `^--([_A-Z]+)--`.
- `driver-section`: `CONFLICTS`, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST`
  and the `*_EXTERNAL` expectations.
- `driver-parse`: unknown `EXPECTF` placeholders and malformed headers.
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
| `reported` | Strict maximum | 21,322 | 98.167587% | Also 75 local compile rejections and 5 refusals by the current driver, not yet certified on Linux |
| `scenario` | Static blocked paths stay unmeasurable | 14,804 | 68.158379% | Reported maximum less all 6,518 `static-blocked` paths |
| `scenario` | Also apply the compile signal to open paths | 14,422 | 66.399632% | Less 382 expected rejections among 510 flagged `static-ready` and `static-review` paths |
| `scenario` | Compile signal only | 20,928 | 96.353591% | Reported maximum less 394 expected rejections among 525 flagged unmeasured paths |
| `scenario` | Compile signal, without `com_dotnet` | 20,891 | 96.183241% | Also less the 37 `platform` paths |

Only the `bound` rows are rigorous. A driver change could remove the five
refusals, and #339 examines them. The scenarios assume every remaining path
passes, so they are optimistic about review paths and depend on static
tiers that can misclassify.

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
| `driver-parse` | 19 | 19 | 194 |
| `env` | 55 | 55 | 249 |
| `ini` | 1,674 | 1,623 | 1,923 |
| `test-extension` | 258 | 183 | 2,181 |
| `library-extension` | 2,586 | 2,138 | 4,767 |
| `sapi` | 546 | 301 | 5,313 |
| `service` | 1,168 | 1,041 | 6,481 |
| `platform` | 37 | 34 | 6,518 |

The snapshot lists every single-reason blocker. The largest are
`extension:intl` (577), `extension:mysqli` (449),
`opcache.file_update_protection` (427), `extension:soap` (361),
`extension:gd` (335), `extension:zend_test` (178), `phar.readonly` (178),
`extension:pdo_mysql` (167), `extension:curl` (164), `phar.require_hash`
(155), `sapi:fpm` (145) and `CONFLICTS` (112).

## Roadmap

The 19 assigned batches are the candidate scopes in
#315 to #318, #324 to #335 and #345 to #347. At up to 160 cases each,
they leave 4,039 `static-ready` or `static-review` paths in those scopes.
Another 2,901 sit outside every scope. The follow-ups below are independent
of those batches and of each other. They are ordered by the paths they can
affect, which are static estimates.

| # | Follow-up | Paths | Owner | Strict effect |
| ---: | --- | ---: | --- | --- |
| 1 | Second review pass over the 19 scopes. Start with `zend-direct-f-z` (427), `dom-extra` (420), `zend-features-a-m` (399), `zend-bugs-high` (368) and `date-extra` (309). | 4,039 | `compatibility/shards/<scope>-2/` | Direct |
| 2 | Hermetic filesystem fixtures in the driver: per-case scratch directories, `__DIR__` fixtures and includes that move with the bundle. Then review `ext/standard/tests/file/` (772), `streams/` (156) and `dir/` (73). | 2,328 | `compatibility/phpt.py` | Makes review paths measurable |
| 3 | INI support by family, each checked in run, VM and embedded: OPcache, including `opcache.file_update_protection` (427 alone); Phar (`phar.readonly`, `phar.require_hash`); session; core directives such as `output_handler`, `open_basedir` and `default_charset`. | 1,623 | `compatibility/phpt.py` | Makes blocked paths measurable |
| 4 | New scopes for unscoped SDK suites: `opcache-values` (278), `zlib-iconv-pcre` (244), `sqlite-pdo` (201), `fileinfo-exif-shmop` (119), `session-values` (112). | 954 | `compatibility/shards/` | Direct |
| 5 | Compile rejection evidence: verify the 36 preview-only and 75 pending cases with full transcripts like #351, then report a separate verified count. Use the static signal only to choose cases. | 111 | `compatibility/shards/compile-diagnostics/` | None by design |
| 6 | Driver parity with `run-tests.php`: section header grammar, `CONFLICTS` as a scheduling hint, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST` and external expectations. Placeholders remain with #339. | 194 | `compatibility/phpt.py` | Makes blocked paths measurable |
| 7 | Audit static blockers against SKIPIF logic, such as `bug40236`, before planning around them. | 6,518 | `compatibility/census/candidates/` | Corrects scenarios |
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
- Scope residuals assume each assigned batch pins 160 cases. Smaller
  batches leave more.
- `test_reachability.py` is not wired into CI. Run it with the census tests.
