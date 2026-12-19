# PHP 8.4.29 verification paths

**Result:** All 21,720 tracked PHP 8.4.29 PHPTs have exactly one verification
path. The Linux certificate has 4,882 strict passes (22.476980%). Under the
current scoring rules, driver and SDK, at most **14,867 paths (68.448435%)**
can earn strict credit. A static compile-diagnostic signal lowers the
estimate to about 14,416 (66.372007%). Strict 100% is impossible under any
rules that keep the strict definition. Compile-time rejections never execute
a VM program, so they need a separate evidence class.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards), the 41 selections registered in
[evidence.py](../evidence.py), three pinned manifests awaiting registration
and the sanitized [baseline](baseline.json) of Linux certificate
`04c870d183691bcde231366b64d76c37806f5be8`.

**Status:** Current. A plan, not evidence. Nothing here changes the census
denominator, the published scores, the registry or the driver.

## What this analysis is

The [census](../README.md) counts strict agreement in imported reports. The
[candidate inventory](../candidates/README.md) groups the unmeasured paths
into review scopes. This analysis puts both into one partition and adds every
other kind of evidence the project holds. It answers three questions:

- What evidence exists for each path, and is it strict?
- How far can strict coverage go under the current rules?
- Which changes unlock the most paths after the 19 assigned review batches?

[reachability.py](reachability.py) reads Git objects and repository files
only. It never checks out files, fetches objects, invokes PHP or runs a PHPT
section. Like the candidate tiers, a path's class grants no permission to
run it.

## Verify the analysis

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Supply a trusted local php-src repository containing the tag and its objects.

~~~sh
reachability=compatibility/census/reachability
repo="$HOME/Sites/php/php-src-8.4.29"
python3 -B "$reachability/reachability.py" "$repo" | cmp - "$reachability/php-8.4.29.reachability"
python3 -B "$reachability/test_reachability.py"
~~~

The tool checks the release against the frozen shard manifest and every
registered manifest against its hash. It then reads each pinned blob and
checks its SHA-256. It does not compare its output with a frozen file, so
registry changes never break it. The [snapshot](php-8.4.29.reachability)
records the state at publication. Its second line holds a fingerprint of
the registry. A different fingerprint explains a difference from the
snapshot. Regenerate the snapshot in a later analysis, not in a selection PR.

The tests need no php-src checkout. They check the classification rules,
the baseline arithmetic, the partition, robustness to registry growth and
the published snapshot.

## Inputs

The [baseline](baseline.json) holds counts only. It contains no rows,
provenance or raw reports. Every number also appears in the public census
tables and selection READMEs:

- `certificate` repeats the outcome counts and the 41 per-selection rows
  (paths, strict passes, expectation only, harness errors). Rows count
  distinct paths, so `stdlib` omits the eight paths it shares with `upstream`.
- `evidence` divides the 340 non-passing certified paths by their published
  follow-up evidence.
- `compile_signal` calibrates the static signal below on certified paths.
- `reported` repeats the local macOS results in the READMEs of
  [zend-bugs-low](../../shards/zend-bugs-low/README.md),
  [zend-bugs-high](../../shards/zend-bugs-high/README.md) and
  [strings-extra](../../shards/strings-extra/README.md). They are pinned
  but not registered, imported or certified.

The tool refuses a baseline whose counts do not add up, or one that
names a selection missing from the registry. It reports newly registered
selections without baseline rows as `registered-uncertified`. It finds
pending manifests under `compatibility/shards/` for planning only. The
census never discovers selections.

## Every path

| Path | Paths | Share | Strict credit |
| --- | ---: | ---: | --- |
| `strict-pass` | 4,882 | 22.476980% | Yes |
| `expectation-only` | 21 | 0.096685% | No. 11 relocated filename lengths with exact probes, 9 without, 1 literal ownership probe |
| `harness-error` | 319 | 1.468692% | No. 69 compile diagnostics with exact transcripts, 213 awaiting full transcripts, 36 with previews only, 1 `__halt_compiler()` payload |
| `pending` | 463 | 2.131676% | No. 440 local strict passes, 6 expectation only, 12 compile diagnostics, 5 driver refusals |
| `ready` | 4,553 | 20.962247% | Not measured |
| `review` | 4,964 | 22.854512% | Not measured |
| `blocked` | 6,518 | 30.009208% | Not measured. Rejected by the current driver or SDK |
| Total | 21,720 | 100% | |

The 69 exact compile diagnostics are the 32 in the
[compile diagnostics probe](../../shards/compile-diagnostics/README.md) and
the 37 [focused class and BCMath checks](../README.md#focused-checks-on-the-six-additions).
[Pull request 351](https://github.com/nWidart/phpc/pull/351) checks the 213
from the 41-report snapshot. The 36 preview-only cases came from the
[26-report snapshot](../README.md#twenty-six-report-snapshot). The 11
probed relocations are in the
[filename length probe](../../shards/path-identity/README.md) and the
focused checks. The literal ownership case is in its
[own diagnostic](../../shards/literal-ownership/README.md).

Tiers follow the [candidate inventory](../candidates/README.md#tiers).
The snapshot splits `review` by its most environment-dependent flag and
`blocked` by its most expensive blocker.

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
- `platform`: `com_dotnet`, which is Windows only.
- `test-extension`: `zend_test`, `dl_test` and the skeleton.
- `library-extension`: every other extension outside the full SDK.

## Limits under current rules

Current rules mean the census scoring, the [driver](../../phpt.py) and the
full SDK profile stay as they are. The compiler may improve.

| Limit | Paths | Share |
| --- | ---: | ---: |
| Strict passes now | 4,882 | 22.476980% |
| Compile diagnostics, certified and pending | 330 | 1.519337% |
| Driver refusals, pending | 5 | 0.023020% |
| Blocked by the driver or SDK | 6,518 | 30.009208% |
| **Strict ceiling** | **14,867** | **68.448435%** |
| Estimated compile diagnostics among 601 flagged open paths | 451 | 2.076427% |
| **Estimated strict ceiling** | **14,416** | **66.372007%** |

The ceiling is an upper bound. It assumes every ready and review path
passes. Many network, process and stdio tests will skip or depend on the
host in a hermetic run.

The compile signal flags a PHPT whose whole expectation consists of
diagnostics ending in a fatal or parse error, other than uncaught exceptions
and resource limits. On the 5,222 certified paths it flagged 424. Those
include 318 of the 319 harness errors. The missed case is the
`__halt_compiler()` payload. The other 106 flagged paths passed, mostly
classes linked at run time. The estimate scales the 601 open flags by the
observed precision of 318/424.

Beyond current rules, the strict definition still caps coverage:

- The 330 known compile rejections can never execute a VM program. Even if
  every other path passed, strict coverage would stop at 21,390
  (98.480663%). With the estimated 451, the cap is about 20,902 (96.233886%).
- The 37 `com_dotnet` paths cannot pass on Linux. A Linux certificate
  therefore also stops at 21,353 (98.310313%) or less.
- `sapi` paths test a SAPI rather than a program. phpc builds CLI programs,
  so these 546 paths need stock-only evidence or new phpc targets.
- An extension or SAPI outside the full SDK requires a different SDK. Its
  results form a new profile. Never add percentages across profiles.

Reaching 100% therefore needs strict passes plus separately reported
evidence classes: verified compile diagnostics, out-of-profile results and
justified exclusions. Keep each class in its own column and never fold it
into strict coverage.

## Unlock order

Each blocked path belongs to its most expensive category. Removing the
categories from cheapest to most expensive makes paths reviewable in this
order. `Sole` counts paths blocked by that category alone.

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
they leave 4,039 ready or review paths in those scopes. Another 2,901
ready or review paths sit outside every scope. The follow-ups below
are independent of those batches and of each other. They are ordered
by the paths they can affect.

| # | Follow-up | Paths | Owner | Strict effect |
| ---: | --- | ---: | --- | --- |
| 1 | Second review pass over the 19 scopes. Start with `zend-direct-f-z` (427), `dom-extra` (420), `zend-features-a-m` (399), `zend-bugs-high` (368) and `date-extra` (309). | 4,039 | `compatibility/shards/<scope>-2/` | Direct |
| 2 | Hermetic filesystem fixtures in the driver: per-case scratch directories, `__DIR__` fixtures and includes that move with the bundle. Then review `ext/standard/tests/file/` (772), `streams/` (156) and `dir/` (73). | 2,328 | `compatibility/phpt.py` | Unlocks review |
| 3 | INI support by family, each checked in run, VM and embedded: OPcache, including `opcache.file_update_protection` (427 alone); Phar (`phar.readonly`, `phar.require_hash`); session; core directives such as `output_handler`, `open_basedir` and `default_charset`. | 1,623 | `compatibility/phpt.py` | Unlocks blocked |
| 4 | New scopes for unscoped SDK suites: `opcache-values` (278), `zlib-iconv-pcre` (244), `sqlite-pdo` (201), `fileinfo-exif-shmop` (119), `session-values` (112). | 954 | `compatibility/shards/` | Direct |
| 5 | Compile diagnostic evidence class: verify the 36 preview-only and 12 pending cases with full transcripts like #351, then report a separate verified count. Use the static signal only to choose cases. | 330 known, about 451 more | `compatibility/shards/compile-diagnostics/` | None by design |
| 6 | Driver parity with `run-tests.php`: section header grammar, `CONFLICTS` as a scheduling hint, `CAPTURE_STDIO`, `XLEAK`, `REDIRECTTEST` and external expectations. Placeholders remain with #339. | 194 | `compatibility/phpt.py` | Unlocks blocked |
| 7 | Relocated filename lengths: make printed lengths match the physical path, following #308 and #348. | 26 | compiler | Converts expectation only |
| 8 | A test-extension profile with `zend_test`, measured separately. | 258 | SDK, new profile | Separate profile |
| 9 | A broader library-extension profile, starting with `intl`, `soap`, `gd`, `curl`, `zip` and `gmp`. | 2,586 | SDK, new profile | Separate profile |
| 10 | Service containers for databases, LDAP and SNMP. Record SAPI and Windows paths as justified exclusions or stock-only evidence. | 1,751 | CI | Separate profile or none |

Follow-up 1 needs no tooling and adds strict passes soonest. Follow-ups 2,
3 and 6 change the shared driver. Each needs its own controls for stock and
fallback paths before any selection relies on it. Follow-ups 8 to 10 change
the SDK or environment. Their results belong in new profiles with their own
certificates.

## Limitations

- The tiers, flags and compile signal are static. They cannot see helpers
  loaded at run time or dynamic calls. Every selection still needs manual review.
- The signal's precision comes from certified Zend and language tests.
  Extension tests may differ.
- `reported` rows are local macOS results. Linux certification may differ.
- Scope residuals assume each assigned batch pins 160 cases. Smaller
  batches leave more.
- `test_reachability.py` is not wired into CI. Run it with the census tests.
