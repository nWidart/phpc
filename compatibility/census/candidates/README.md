# PHP 8.4.29 candidate inventory

**Result:** 16,498 of 21,720 tracked PHP 8.4.29 PHPTs are unmeasured. They
fall into 19 disjoint review scopes and one unscoped remainder. A static
screen marks 4,970 candidates ready, 5,027 for review and 6,501 blocked.
The 30% target needs 6,516 strict matches, 1,634 more than the current
4,882. The 19 scopes hold 7,093 ready or review candidates, at least 160
in each. At 120 kept cases per scope, the scopes supply 2,280 cases.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards) and the 41 selections registered in
[evidence.py](../evidence.py) at `7339e8f`. The tiers use the driver from
[issue 339](https://github.com/nWidart/phpc/issues/339).

**Status:** Current. Candidates are not evidence of agreement.

## Snapshot history

The first snapshot came from
[`8416401`](https://github.com/nWidart/phpc/blob/841640143c186b2c20fc3c1fe98d5a0c2a764fc8/compatibility/census/candidates/php-8.4.29.candidates).
It marked 4,961 ready, 5,014 review and 6,523 blocked. Scope selections
made from it, such as `strings-extra`, keep it as their source. Read their
pools at that commit.

Issue 339 made the driver treat unknown EXPECTF percent sequences, such as
`%n`, `%X` and `%E6`, as literal text, as PHP 8.4.29 `run-tests.php` does.
That removed the 33 `driver:unknown_EXPECTF_placeholder` blockers. Nine of
those candidates are now ready and 13 are review. Eleven stay blocked by an
extension or INI directive. Pools, candidates and measured paths are
unchanged.

| Scope | Before | After |
| --- | --- | --- |
| `strings-extra` | 118 ready, 187 review, 34 blocked | 123 ready, 189 review, 27 blocked |
| `date-extra` | 216 ready, 253 review, 20 blocked | 220 ready, 259 review, 10 blocked |
| `core-extensions` | 238 ready, 166 review, 77 blocked | 238 ready, 168 review, 75 blocked |
| Unscoped | 359 ready, 2,542 review, 5,895 blocked | 359 ready, 2,545 review, 5,892 blocked |

The `standard-general` and `mbstring-values` tiers are unchanged. Their
list hashes changed because blocked candidates lost the driver reason.

## What this inventory is

The [census](../README.md) counts strict evidence for reviewed paths. This
inventory lists everything the census has not measured yet. It never counts
a candidate as a pass, failure, skip or unmeasured result. Those counts
come only from imported reports. Every candidate keeps its place in the
21,720-path denominator.

[candidates.py](candidates.py) reads Git objects only. It never checks out
files, fetches objects, invokes PHP or runs any PHPT section. Membership in
a scope or a `ready` tier grants no permission to run a test. A PHPT can run
arbitrary code, including in SKIPIF and CLEAN. Review every executable
section and dependency before any separate measurement.

## Verify the inventory

Use Python 3.9+ and Git with `--no-lazy-fetch` from the repository root.
Supply a trusted local php-src repository containing the tag and its objects.

~~~sh
candidates=compatibility/census/candidates
repo="$HOME/Sites/php/php-src-8.4.29"
python3 -B "$candidates/candidates.py" "$repo" | cmp - "$candidates/php-8.4.29.candidates"
python3 -B "$candidates/candidates.py" "$repo" --list zend-gh-issues
python3 -B "$candidates/candidates.py" "$repo" --list all | wc -l
python3 -B "$candidates/test_candidates.py"
~~~

The tool first checks the release against the frozen shard manifest. It
then reads each of the 41 registered manifests and checks its hash and pins.
It removes the 5,222 measured paths and reads each remaining blob by tree
path. Each blob must match its pinned SHA-256. The tool refuses to print a
summary or list that differs from the
[frozen summary](php-8.4.29.candidates).

The first summary line pins the tag, commit, all paths, measured paths and
candidates. Each `scope` line records the pool size, tier counts and the
SHA-256 of its expanded `--list` output. `suite` lines group the same
candidates by suite. `blocker` and `flag` lines count each reason. All
counts are deterministic and independent of the checkout state.

## Tiers

Each candidate receives exactly one tier from its bytes alone.

| Tier | Meaning |
| --- | --- |
| `blocked` | The [driver](../../phpt.py) would reject a section, INI directive or ENV variable, or the test needs an extension or SAPI outside the full SDK. |
| `review` | Driver-compatible, but it has SKIPIF, CLEAN, INI, ARGS, STDIN, ENV, XFAIL, FLAKY, FILE_EXTERNAL or EXPECTREGEX sections, or text suggesting filesystem, include, process, network, clock, randomness, memory or stdio access. |
| `ready` | Driver-compatible with none of the above. It still needs manual review. |

The section check reuses the driver's parser, INI allowlist and ENV rules.
The full SDK extensions are PHP's always-enabled modules plus the
[configure profile](../../../experiments/embedded/configure.sh). The
`extension:` reasons come from the suite directory, the EXTENSIONS section and
`extension_loaded()` calls in SKIPIF.

The text patterns are deliberately broad. A comment or string can raise a
flag, and code that builds a function name at run time can avoid one. A
`ready` tier therefore proves nothing about safety or determinism.

## Scopes

Scopes partition all candidates. Each candidate belongs to the first
matching scope in [`SCOPES`](candidates.py), so the pools cannot overlap.
Directories include subdirectories unless the rule says direct children.

The first wave is reserved for #315 to #318. Other scopes have no issue yet
and are proposals for later waves. A reviewer chooses 120 to 160 cases from
one pool, reads every section, defers unsafe or environment-dependent cases
and freezes the selection under `compatibility/shards/<scope>/`. A later
scope can be renamed when its issue is opened. Keep its rule unchanged so
earlier pools stay disjoint.

| Scope | Issue | Rule | Pool | Ready | Review | Blocked |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `zend-bugs-low` | #315 | Direct `Zend/tests/bug<N>*`, N below 60000 | 384 | 338 | 43 | 3 |
| `zend-bugs-high` | #316 | Direct `Zend/tests/bug<N>*`, N at least 60000 | 535 | 462 | 66 | 7 |
| `array-extra` | #317 | `ext/standard/tests/array/` | 443 | 282 | 128 | 33 |
| `strings-extra` | #318 | `ext/standard/tests/strings/` | 339 | 123 | 189 | 27 |
| `zend-gh-issues` | - | Direct `Zend/tests/gh<N>*` | 207 | 170 | 27 | 10 |
| `zend-direct-a-e` | - | Other direct `Zend/tests/` files starting with a to e | 288 | 225 | 58 | 5 |
| `zend-direct-f-z` | - | All other direct `Zend/tests/` files | 605 | 380 | 207 | 18 |
| `zend-type-declarations` | - | `Zend/tests/type_declarations/` | 326 | 303 | 20 | 3 |
| `zend-features-a-m` | - | Other `Zend/tests/` subdirectories starting with a to m | 573 | 457 | 102 | 14 |
| `zend-features-n-z` | - | All other `Zend/tests/` subdirectories | 452 | 374 | 37 | 41 |
| `php-language` | - | `tests/` | 427 | 147 | 128 | 152 |
| `standard-general` | - | `ext/standard/tests/general_functions/` | 315 | 95 | 142 | 78 |
| `standard-values` | - | `math`, `serialize`, `url`, `password`, `class_object`, `versioning` and `crypt` under `ext/standard/tests/` | 294 | 140 | 149 | 5 |
| `date-extra` | - | `ext/date/tests/` | 489 | 220 | 259 | 10 |
| `spl-extra` | - | `ext/spl/tests/` | 363 | 184 | 158 | 21 |
| `dom-extra` | - | `ext/dom/tests/` | 611 | 295 | 285 | 31 |
| `mbstring-values` | - | `ext/mbstring/tests/` | 329 | 81 | 180 | 68 |
| `core-extensions` | - | `reflection`, `hash`, `tokenizer`, `ctype`, `json`, `bcmath`, `random` and `filter` under `ext/` | 481 | 238 | 168 | 75 |
| `xml-family` | - | `simplexml`, `xml`, `xmlreader`, `xmlwriter` and `libxml` under `ext/` | 241 | 97 | 136 | 8 |
| Unscoped | - | Everything else | 8,796 | 359 | 2,545 | 5,892 |

Some later pools have fewer than 120 ready cases. Reviewers there must
take some `review` cases or stop short of 120. Earlier selections already
took many short programs from several of these directories. Expect longer
programs and more deferrals than in the first 41 selections.

### Headroom

The last 2,090 newly registered cases gave 1,874 strict passes (89.7%).
At that rate, 1,822 kept cases would close the 1,634-case gap. The four
reserved scopes provide at most 640. The next eight later scopes at 150
cases each add 1,200, for 1,840 in total. Eleven later scopes at 120
cases each would provide 1,960 with the first wave. The remaining scopes are
spare capacity for cases beyond 30%. These estimates assume similar
agreement on harder material, so treat them as planning figures.

### Deferred families

The unscoped remainder holds whole families that need another runtime,
privileges or a different harness. Do not take them into a later scope
without a separate plan.

| Family | Candidates | Main reason |
| --- | ---: | --- |
| Extensions outside the SDK | 3,876 | `soap`, `intl`, `mysqli`, `gd`, `curl`, `pdo_mysql`, `ldap`, `zip`, `ffi`, `zend_test` and others |
| `ext/standard/tests/` `file`, `streams`, `dir`, `http`, `network`, `filters`, `image`, `mail` and `dns` | 1,436 | Mostly filesystem, stream wrappers or network |
| `ext/opcache` | 1,003 | 725 blocked by INI such as `opcache.file_update_protection`, JIT and preload |
| `openssl`, `sockets`, `pcntl`, `posix`, `zlib`, `pdo`, `sqlite3`, `exif` and `fileinfo` under `ext/` | 974 | Network, processes, privileges or fixture files |
| `ext/phar`, `ext/session` | 867 | Writable archives, session INI and headers |
| `sapi/` | 390 | Subprocesses or a SAPI other than the CLI |
| Other SDK suites | 250 | `pcre`, `iconv`, `pdo_sqlite`, `shmop` and the remaining `ext/standard/tests/` directories. Spare capacity for a later scope. |

The [frozen summary](php-8.4.29.candidates) lists exact counts for every
suite, blocker and flag.

## Limitations

- The screen is static. It cannot see helpers loaded at run time, dynamic
  calls or behavior that depends on the host. Every selection still needs a
  full manual review.
- The SDK extension list mirrors the configure profile. A different SDK
  build changes which candidates are blocked.
- Blocked candidates stay in the denominator. Some may become measurable
  with driver or SDK changes.
- `test_candidates.py` is not wired into CI. Run it with the census tests.
  It needs no php-src checkout.
