# PHP 8.4.29 candidate inventory

**Result:** 12,140 of 21,720 tracked PHP 8.4.29 PHPTs are unmeasured. They
fall into 19 disjoint review scopes and one unscoped remainder. A static
screen marks 1,228 candidates ready, 4,411 for review and 6,501 blocked.
Each scope supplied one registered selection of the same name. Together
they took 2,851 cases: 2,568 ready, 283 review and no blocked candidates.
Twelve scopes then supplied a registered second batch. These took 1,507
more: 1,174 ready, 333 review and none blocked. The scopes still hold 2,735
ready or review candidates.

**Setup:** Pinned php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`), the frozen
[shard manifest](../php-8.4.29.shards) and the 72 selections registered in
[evidence.py](../evidence.py). The tiers use the driver from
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

Registering the 19 scope selections for the
[60-report snapshot](../README.md#sixty-report-snapshot) removed their
2,851 paths from the pools. The unscoped remainder and every blocked count
are unchanged. Each scope pool shrank by exactly its selection size.

Registering the twelve [second batches](#second-batches) in #470 removed
1,507 more paths. The previous summary is at
[`0796e68`](https://github.com/nWidart/phpc/blob/0796e68593ca1911959303e7c3b43350a0327c39/compatibility/census/candidates/php-8.4.29.candidates).
Each of the twelve pools shrank to the remainder that the
[offline check](#offline-check-of-the-twelve-batches) predicted. The other
seven pools, the unscoped remainder and every blocked count are unchanged.
Only `flag` counts changed, because the removed candidates carried them.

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
python3 -B "$candidates/test_preflight.py"
~~~

The tool first checks the release against the frozen shard manifest. It
then reads each of the 72 registered manifests and checks its hash and pins.
It removes the 9,580 measured paths and reads each remaining blob by tree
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
matching scope in [`SCOPES`](../scopes.py), so the pools cannot overlap.
Directories include subdirectories unless the rule says direct children.

Each scope supplied one reviewed selection under
`compatibility/shards/<scope>/`, starting with #315 to #318. The census
registry requires every pin of those selections to belong to the scope of
the same name. Keep the rules unchanged so the registered selections and
the remaining pools stay disjoint. A further selection from a remaining
pool needs a new name and its own review and registration.

| Scope | Issue | Rule | Pool | Ready | Review | Blocked |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `zend-bugs-low` | #315 | Direct `Zend/tests/bug<N>*`, N below 60000 | 224 | 191 | 30 | 3 |
| `zend-bugs-high` | #316 | Direct `Zend/tests/bug<N>*`, N at least 60000 | 375 | 310 | 58 | 7 |
| `array-extra` | #317 | `ext/standard/tests/array/` | 283 | 122 | 128 | 33 |
| `strings-extra` | #318 | `ext/standard/tests/strings/` | 196 | 9 | 160 | 27 |
| `zend-gh-issues` | - | Direct `Zend/tests/gh<N>*` | 47 | 10 | 27 | 10 |
| `zend-direct-a-e` | - | Other direct `Zend/tests/` files starting with a to e | 128 | 65 | 58 | 5 |
| `zend-direct-f-z` | - | All other direct `Zend/tests/` files | 445 | 220 | 207 | 18 |
| `zend-type-declarations` | - | `Zend/tests/type_declarations/` | 169 | 146 | 20 | 3 |
| `zend-features-a-m` | - | Other `Zend/tests/` subdirectories starting with a to m | 426 | 310 | 102 | 14 |
| `zend-features-n-z` | - | All other `Zend/tests/` subdirectories | 298 | 221 | 36 | 41 |
| `php-language` | - | `tests/` | 270 | 14 | 104 | 152 |
| `standard-general` | - | `ext/standard/tests/general_functions/` | 217 | 9 | 130 | 78 |
| `standard-values` | - | `math`, `serialize`, `url`, `password`, `class_object`, `versioning` and `crypt` under `ext/standard/tests/` | 134 | 22 | 107 | 5 |
| `date-extra` | - | `ext/date/tests/` | 357 | 90 | 257 | 10 |
| `spl-extra` | - | `ext/spl/tests/` | 203 | 24 | 158 | 21 |
| `dom-extra` | - | `ext/dom/tests/` | 451 | 135 | 285 | 31 |
| `mbstring-values` | - | `ext/mbstring/tests/` | 182 | 19 | 95 | 68 |
| `core-extensions` | - | `reflection`, `hash`, `tokenizer`, `ctype`, `json`, `bcmath`, `random` and `filter` under `ext/` | 343 | 121 | 147 | 75 |
| `xml-family` | - | `simplexml`, `xml`, `xmlreader`, `xmlwriter` and `libxml` under `ext/` | 103 | 5 | 90 | 8 |
| Unscoped | - | Everything else | 8,796 | 359 | 2,545 | 5,892 |

Most remaining pools hold few `ready` cases. Earlier selections took the
short self-contained programs, so expect longer programs and more deferrals
in any further selection.

### Headroom

Before the 19 scope selections were registered, the 30% target needed 1,634 strict matches beyond the
4,882 in the Linux certificate. The 19 scope selections add 2,851 cases. In
the [frozen macOS snapshot](../README.md#sixty-report-snapshot) 2,654 of them
passed strictly. Only the Linux census can certify the result.

The Linux certificate of all 72 selections at
`689127725e18514f96c1ed70bf07851709516e98` has 8,731 strict matches. The
50% milestone needs 2,129 more. The
[reachability plan](../reachability/README.md#plan-to-10860-strict-matches)
proposes disjoint batches from the remaining pools and lists the scope rule
changes they need. Its yields are static estimates, not measurements.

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

## Numbered batches

A scope can supply further reviewed batches from the pool that remains
after its earlier selections. [`scopes.owner()`](../scopes.py) maps a
canonical numbered name `<scope>-<n>` to its scope, for every scope in
`SCOPES` and every `n` of 2 or more. Examples are `zend-bugs-low-2`,
`zend-bugs-low-3` and `strings-extra-2`. The number uses ASCII digits
without a sign or leading zero. Every other name owns no scope, for example
`zend-bugs-low-1`, `zend-bugs-low-02`, `zend-bugs-low-2-2`,
`zend-bugs-low3`, `upstream-2` or `zend-calls-2`. No scope name may end in
a hyphen and a number, so a name never matches two scopes. The ownership of
the 72 registered selections is unchanged: the 19 scope selections own their
scopes, the twelve second batches own theirs, and the other selections own
none.

When the census registers a numbered batch with `scoped()`, it requires
every pin to satisfy the original scope's first-match rule. A batch number
grants no extra paths. For example, `zend-bugs-low-4` may not hold
`Zend/tests/bug60001.phpt`, because the first-match rule gives that path to
`zend-bugs-high`. The
census also keeps the overlap check against every registered manifest.

### Pool check

Before registration, check each numbered batch against the remaining pools.
Give each batch as its name, its manifest, the reviewed case count and the
reviewed SHA-256 of the whole manifest. Take the count and digest from the
batch's review, never from the manifest itself.

~~~sh
python3 -B "$candidates/candidates.py" "$repo" \
  --batch zend-features-a-m-3 compatibility/shards/zend-features-a-m-3/php-8.4.29.sha256 \
  "$size" "$sha256"
~~~

Repeat `--batch` for several batches. The tool first verifies the release,
the registered manifests and the frozen summary, as above. It then rejects
a batch for any of these reasons:

- The name is not a canonical numbered batch of an existing scope, or it
  is already registered.
- The manifest hash, case count, a pin or a path format differs from the
  release or the review.
- A pin falls outside the original scope's rule.
- A pin is no longer a candidate, because a registered selection measures it.
- Two batches claim the same path.

Each `batch` line gives the scope, case count, static tiers and manifest
digest. Each `scope` line gives the pool, the union of that scope's batches
and the paths that would remain. The check changes no selection, pool,
denominator or score. It runs no PHPT.

A registered name is never a pending batch, so the check rejects all
twelve second batches.

### Proposed third batch of `zend-features-a-m`

The [reachability plan](../reachability/README.md#proposed-batches)
proposes `zend-features-a-m-3` as the next batch: 160 `ready` paths with
path-list digest
`ea3f6ce472dcb5c8fc41a93ee8d06e8d7683c6c2de78cb240021a732ba81dfec`. On
2026-12-20 the plan's `--batch zend-features-a-m-3` output against the
tagged PHP 8.4.29 repository hashed to that digest and held 160 paths. A
temporary manifest of those paths with their release pins passed the pool
check:

~~~text
batch zend-features-a-m-3 scope zend-features-a-m cases 160 ready 160 review 0 blocked 0 sha256 9d65f1c522403b0b4434fad40283fb4e3690d41034877aeb9514c6444658ef21
scope zend-features-a-m pool 266 consumed 160 remaining 106
candidates 12140 consumed 160 remaining 11980
~~~

The same manifest failed as `zend-features-a-m-03` (unknown name), as
`zend-features-n-z-3` (out-of-scope pin) and as `zend-features-a-m-2`
(already registered). This manifest is not a reviewed selection. It is
not committed, registered or executed. The batch still needs a full manual
review, its own shard and a registration PR.

### Second batches

Twelve scopes supplied a second reviewed batch, registered since #470.
[`SECOND_BATCHES`](../scopes.py) still lists these twelve names for the
retired probe and its tests. Ownership now comes from `owner()`. Before
registration, each batch passed the pool check above.

The [second-batch Linux probe](../../ci/second-batches.md) repeated these
checks in CI. It then measured all twelve batches together on one Linux
ARM64 build, without registering them. Registration retired it.

#### Offline check of the twelve batches

On 2026-12-20 all twelve batches passed against the tagged PHP 8.4.29
repository, with the frozen summary unchanged. Eleven manifests are on
`main` at `cae9ee0`. The `standard-values-2` manifest came from the pending
review in #439 at `558c026`. Each count and digest matched the batch's
review. Together they hold 1,507 disjoint paths. None was blocked.

| Batch | Cases | Ready | Review | Pool | Remaining |
| --- | ---: | ---: | ---: | ---: | ---: |
| `zend-bugs-low-2` | 160 | 156 | 4 | 224 | 64 |
| `zend-bugs-high-2` | 160 | 151 | 9 | 375 | 215 |
| `array-extra-2` | 123 | 102 | 21 | 283 | 160 |
| `zend-direct-f-z-2` | 160 | 118 | 42 | 445 | 285 |
| `zend-type-declarations-2` | 143 | 143 | 0 | 169 | 26 |
| `zend-features-a-m-2` | 160 | 115 | 45 | 426 | 266 |
| `zend-features-n-z-2` | 160 | 157 | 3 | 298 | 138 |
| `standard-values-2` | 48 | 7 | 41 | 134 | 86 |
| `date-extra-2` | 44 | 31 | 13 | 357 | 313 |
| `spl-extra-2` | 29 | 8 | 21 | 203 | 174 |
| `dom-extra-2` | 160 | 85 | 75 | 451 | 291 |
| `core-extensions-2` | 160 | 101 | 59 | 343 | 183 |
| Total | 1,507 | 1,174 | 333 | 13,647 candidates | 12,140 |

### Report preflight

[`preflight.py`](preflight.py) checks the batches together with their
driver reports, as registration would, without registering anything. It
accepts the same canonical numbered names as `--batch` and rejects the
twelve registered second batches. Its tests remove them from the registry
in memory to keep that check covered, and check a third batch against the
full registry. Give
each batch as its name, its reviewed case count and manifest SHA-256, and
its report. The manifest is read from `compatibility/shards/<name>/`.
Give the full compiler revision that every report must record.

~~~sh
python3 -B "$candidates/preflight.py" "$repo" --revision "$revision" \
  --batch zend-features-a-m-3 "$size" "$sha256" "$reports/zend-features-a-m-3.json"
~~~

The tool repeats every `--batch` check above. It then adds the batches to
the registry in memory only and runs the census import on the reports. That
import checks the report schema, pins, counts, SDK baseline, scheduling
policy, overlap with every registered manifest, and one compiler and SDK
identity across all reports. It finally classifies each row with the
census rules and checks it with `accepted()`, as the public Linux census
does.

Any failure in these checks stops the tool with exit status 2 and a fixed
message that names only the failed stage: the arguments, reading a report,
or validation. Error details can hold private paths or
report fields, so the tool never prints them. Use the library function
`preflight.preflight()` locally when you need the detail.

The output gives counts per report and in total, the report digests and
the build identity. It never prints a report row, a reason or a recorded
path. Each `blocker` line names a gate that still stops registration:

- `target`: the reports do not come from the Linux aarch64 SDK that the
  public census requires.
- `unexpected OUTCOME N pack_match M`: N rows have an outcome that the
  public census does not accept. It would report them as a regression.
  M of them have a pack diagnostic that matched stock. That proves only
  the pack step. It says nothing about the embedded link output.

The last line is `status ready` (exit status 0) or `status blocked`
(exit status 1). The tool never changes a selection, exception, policy or
score, and never counts a non-pass as a pass.

On 2026-12-20 the tool checked all twelve macOS review reports. All passed
validation with one compiler revision (`bca4c77`) and one SDK fingerprint.
The frozen summary was unchanged. The 1,507 rows were classified as
follows:

| Outcome | Rows | Not accepted |
| --- | ---: | ---: |
| pass | 1,194 | 0 |
| harness error (pack diagnostic matched stock) | 257 | 257 |
| expectation only | 28 | 28 |
| comparison failure | 20 | 20 |
| diagnostic only (unseeded, #443) | 3 | 0 |
| skip | 3 | 3 |
| xfail (`gh10519`) | 1 | 0 |
| unsupported | 1 | 1 |

The status was `blocked`, for two reasons:

- The reports come from `phpc-8.4.29-darwin-aarch64-v2`, not the Linux
  SDK.
- 309 rows are not accepted. The 20 comparison failures are the
  `zend-direct-f-z-2` script reads from #421. The other 289 need either a
  reviewed entry in [`reviewed.py`](../../ci/reviewed.py) or a fix. Decide
  that from the Linux run, not from macOS evidence.

Real-repository negative controls were rejected as expected: a wrong count,
a wrong manifest digest, an unknown name, a duplicate batch, another
batch's report, an altered pin, a dropped row, a different recorded
revision, a different SDK fingerprint, and a wrong `--revision`.

### Registration

#470 registered all twelve batches. It kept every condition below:

- Each batch is in `SELECTIONS` with `scoped()` and its reviewed count and
  digest. The frozen summary, the
  [reachability snapshot](../reachability/README.md) and the measured-path
  counts in the tests and documentation are regenerated. The registry
  holds 72 selections and 9,580 distinct paths. 12,140 candidates remain.
  Every earlier path keeps its owner.
- The reviewed upstream XFAIL `ext/spl/tests/gh10519.phpt` stays in
  `spl-extra-2`. Since #437 the census counts it as `xfail`, never as a
  strict pass.
- The three random tests from #429 stay in `core-extensions-2`. Since #443
  the census counts them as `diagnostic_only`, never as strict passes. The
  [batch review](../../shards/core-extensions-2/README.md) lists them.
- The 20 script read failures from #421 stay in `zend-direct-f-z-2` as
  comparison failures. They lower tested agreement. See the
  [batch review](../../shards/zend-direct-f-z-2/README.md). Since #454 the
  census and this preflight accept them as
  [known Linux comparison failures](../README.md#known-linux-comparison-failures)
  only when a Linux report carries their exact transcript digests. They
  stay failures with zero credit.
- The 257 pack refusals in six batches stay harness errors with zero
  credit. The census and this preflight accept them as
  [reviewed refusals](../README.md#reviewed-second-batch-refusals) only
  when a Linux report carries their exact stock and run digests and the
  driver found the complete pack and link output equal to stock. The macOS
  reports predate the link comparison, so the preflight still counts them.
- The 28 expectation-only comparisons stay failed comparisons with zero
  credit. The census and this preflight accept them as
  [reviewed expectation-only comparisons](../README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases)
  only when a Linux report carries their exact stock exit and digests, and
  for the five [truncated traces](../README.md#truncated-traces) the driver's
  trace digests. The three skips and one unsupported case are
  accepted with their exact reasons only on the Linux SDK, so the macOS
  preflight still counts them.
- The probe in #469 found every one of these 313 rows on Linux with its
  reviewed evidence. That run is diagnostic. A
  [full Linux census](../../ci/README.md#reproduce-the-release-census) of
  all 72 selections on one compiler revision and SDK must still certify
  the result. The census rejects mixed fingerprints. The batch reviews are
  macOS evidence only.

## Limitations

- The screen is static. It cannot see helpers loaded at run time, dynamic
  calls or behavior that depends on the host. Every selection still needs a
  full manual review.
- The SDK extension list mirrors the configure profile. A different SDK
  build changes which candidates are blocked.
- Blocked candidates stay in the denominator. Some may become measurable
  with driver or SDK changes.
- `test_candidates.py` and `test_preflight.py` are not wired into CI. Run
  them with the census tests. They need no php-src checkout.
