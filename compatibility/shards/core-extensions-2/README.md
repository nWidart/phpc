# PHP 8.4.29 core extensions, second batch

**146 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations. `phpc run` matched stock on 158 tests. The relocatable VM
matched stock exit status, stdout and stderr on 146 tests, and the linked
embedded program on 147, under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 14 strict failures. Every failure still matched
its expectation in each failing mode, so the driver reports all 14 as
`EXPECTATION_MATCH`. No cases were skipped, unsupported by the driver or
timed out. No case failed before VM or embedded execution.

| Extension | Selected | Strict passes | Expectation-only matches |
| --- | ---: | ---: | ---: |
| json | 2 | 2 | 0 |
| random | 55 | 52 | 3 |
| reflection | 103 | 92 | 11 |

Stock exited 0 on 156 tests and 255 on four. Three of those four were
strict passes, with uncaught errors from `engine_unsafe_throws` (random),
`bug64007` and `bug76536` (reflection). The fourth, `ReflectionFiber_basic`,
is one of the path differences below.

## Expectation-only matches

Eleven reflection tests print a script path or a name that contains one.
Both targets matched each `EXPECTF` pattern, but the string length differs
from stock. Stock printed lengths of 105 to 163 bytes. The targets printed
lengths 70 to 78 bytes shorter for the same tests. This is consistent with the
shorter runtime path in relocated targets reported for the
[F to Z batch](../zend-direct-f-z-2/README.md#diagnostics) and the
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
`phpc run` matched stock on all eleven. Names below are under
`ext/reflection/tests/` and omit `.phpt`.

| Printed value | Cases |
| --- | --- |
| Executing file or trace `file` of a fiber | `ReflectionFiber_backtrace`, `ReflectionFiber_basic`, `ReflectionFiber_bug_gh11121_1`, `ReflectionFiber_bug_gh11121_2`, `ReflectionFiber_errors`, `ReflectionFiber_notrace_2` |
| Trace `file` or `function` of a generator | `ReflectionGenerator_basic`, `ReflectionGenerator_getTrace`, `ReflectionGenerator_in_Generator` |
| Anonymous class or closure name | `gh22681/ReflectionClass_name`, `gh22681/ReflectionFunctionAbstract_name` |

Three random tests print values from an unseeded engine. Their `EXPECTF`
patterns accept any value, so the expectations held in every mode. The
transcripts differ whenever the values differ, so their strict results do
not reproduce from run to run:

- `01_functions/bug46587` prints `mt_rand(3, 8)`. Stock printed
  `int(3)`, `run` `int(8)`, and the VM and embedded program `int(4)`.
- `01_functions/lcg_value_deprecation` prints one `lcg_value()`. All
  four values differed.
- `03_randomizer/methods/getFloat_error` asks the default secure engine
  for a float between `1.0` and `1.0 + PHP_FLOAT_EPSILON`. Stock, `run`
  and the embedded program printed `float(1)`. The VM printed
  `float(1.0000000000000002)`.

The review did not defer these three before the run. They stay in the
manifest with their pins and raw results unchanged. The census classifies
them as [unseeded diagnostics](../../census/README.md#unseeded-transcripts),
so a chance strict pass earns no credit. With that classification this
report has 146 strict passes, 11 expectation-only matches and three
diagnostic-only results.

These results measure agreement on the selected inputs. They do not
measure native dispatch or agreement on the deferred cases.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `729daa542879ac3830e73330516a60e8e9bbd1a0`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, a 30-second timeout and no automatic extensions,
from 03:17 to 03:22 UTC. The shared host had load averages near 3
(one-minute and five-minute) at the start. A shared two-slot lock kept
other local census runs out. This report makes no timing claims.

Each whole-file SHA-256 matched the tagged blob, the inventory, the
checkout, the candidate list and the report row. The manifest, checkout
files, compiler and SDK archive hashes held across the run. The SDK
fingerprint matched the frozen census. The raw report and the review log
stay private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census.

## Selection and manual review

The pool is the 343 `core-extensions` candidates that remained after the
[first batch](../core-extensions/README.md). Its expanded `--list` output
has SHA-256
`861b3557da499782f524cce1349396b0c6f84801ff3a7a83f0cfe17a5d694e5f`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I regenerated the list on main at `729daa5` and got
the same bytes. The pool has 121 ready, 147 review and 75 blocked paths.
None of the selected paths appears in another manifest.

I fixed the rules and reviewed the pool in inventory order. The run
started only after I froze the manifest. Every selected path was kept,
regardless of outcome.

| Disposition | Count | Paths |
| --- | ---: | --- |
| Selected | 160 | 2 `json`, 55 `random` and 103 `reflection` |
| Blocked tier | 75 | Listed below |
| First-batch deferrals | 61 | The non-blocked `bcmath`, `ctype`, `filter`, `hash`, `json` and `tokenizer` paths. Each keeps the reason the [first batch](../core-extensions/README.md#selection-and-manual-review) lists |
| Deferred in review | 39 | 22 `reflection` and 17 `random`, listed below |
| Reviewed, left unclaimed | 8 | The last eight safe `reflection` paths, after the 160th selection |

The 75 blocked paths need `bcmath.scale` (38), `filter.default` (6) or
another INI value outside the runtime profile (5), OPcache with
`enable_cli=1` (5), `GET` or `POST` input (9), `zend_test` (6) or
environment variables (4). Two reflection tests, `009` and `025`, contain
lines the driver reads as unknown section headers.

I read every executable section and dependency of the 205 `random` and
`reflection` paths that are not blocked, and of `json/pass001.1` and
`json/pass001.1_64bit`. The first batch had deferred all of `random` and
`reflection` as a group. The two `json` paths were blocked in its pool by
an unknown `EXPECTF` placeholder and left that tier with issue 339.
I deferred the following 39 paths before execution. Names omit `ext/`
and `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Includes a fixture | 21 | `random/tests/02_engine/all_serialize_user`, `user_compatibility`, `random/tests/03_randomizer/compatibility_user`, `construct_twice`, `serialize`, and `methods/getBytes`, `getBytesFromString`, `getBytesFromString_fast_path`, `getFloat`, `getFloat_equal_steps`, `getInt`, `nextFloat`, `nextInt`, `pickArrayKeys`, `shuffleArray`, `shuffleBytes` (all `engines.inc`); `reflection/tests/ReflectionFunction_getFileName.001`, `bug64936`, `bug74454`, `gh11937_1`, `gh11937_2` |
| INI outside the embedded runtime profile | 9 | `opcache.save_comments`: `reflection/tests/005`, `ReflectionClass_getDocComment_001`, `ReflectionFunction_getDocComment.001`, `ReflectionMethod_getDocComment_basic`, `ReflectionMethod_getDocComment_property_list`, `ReflectionProperty_basic2`, `ReflectionProperty_getDocComment_basic`, `bug36308`; `disable_functions`: `ReflectionFunction_isDisabled_basic` |
| Evaluates PHP source | 6 | `reflection/tests/bug29268`, `gh22681/ReflectionClassConstant_doc_comment`, `ReflectionClass_doc_comment`, `ReflectionEnum_case_doc_comment`, `ReflectionFunctionAbstract_doc_comment`, `ReflectionProperty_doc_comment` |
| Declares `opcache` in EXTENSIONS, so it would skip | 2 | `reflection/tests/ReflectionZendExtension`, `ReflectionZendExtension_error` |
| SKIPIF requires a 32-bit build | 1 | `random/tests/03_randomizer/methods/nextInt_64_engine_on_32_platform` |

`bug64936` also evaluates source and sets `opcache.save_comments`.

The eight reviewed but unclaimed paths are under `reflection/tests/`:
`property_hooks/bug_001`, `property_hooks/gh15718`,
`property_hooks/gh17713`, `types/ReflectionType_001`, `types/dnf_types`,
`types/dnf_types_with_null`, `types/intersection_types` and
`types/union_types`. They stay in the pool for a later shard.

I read each selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has `TEST`, `FILE` and one
expectation (85 `EXPECT` and 75 `EXPECTF`). Optional sections:

- `SKIPIF` (5). `json/pass001.1_64bit` and
  `random/.../getInt_expansion_64` check `PHP_INT_SIZE`.
  `ReflectionClass_isSubclassOf_error2` and `bug76536` read
  `SKIP_PRELOAD`. `ReflectionExtension_bug66218` checks that `dl()`
  exists. None loads a module.
- `INI` (3). `serialize_precision=-1` for both `pass001.1` tests and
  `precision=14` for `bug29986`.
- `EXTENSIONS` (4). `dom` for `016` and
  `ReflectionExtension_getDependencies_basic`, `ctype` for
  `ReflectionExtension_getClassNames_variation1` and `simplexml` for
  `gh16187`.

The programs use fixed inputs and SDK built-ins. No selected test writes
files, reads external files, or needs processes or network access.
Strings such as URLs in `pass001.1` appear only as JSON data. The 55
random tests use seeded engines, user engines with fixed output, argument
errors, or range checks on unseeded values. Three print an unseeded value,
as described above. `engine_unsafe_exits` calls `exit()` from a user
engine. The largest loops run 10,000 iterations.
`ReflectionClassConstant_double_construct` and
`ReflectionMethod_double_construct_closure` compare `memory_get_usage()`
before and after 1,000 calls.

The reflection cases cover classes, methods, properties, constants,
parameters and their defaults, internal parameter defaults, extensions,
closures, fibers, generators, attributes, union, intersection and DNF
return types, property hooks, and NUL bytes in names. The random cases
cover `mt_rand()` and `rand()` compatibility, `random_bytes()` and
`random_int()`, Mt19937, PCG and Xoshiro engine values, seeding, jumps and
serialization, broken user engines, and Randomizer methods.

## Reproduce offline

Run in Bash from the repository root on macOS with Python 3.9+, Git
supporting `--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute
paths for `PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private
directory outside the repository). Verify compiler provenance before
setting the revision. Review all sections again before changing any pins.
Keep raw reports private.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/core-extensions-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/core-extensions-2/php-8.4.29.sha256
report="${PRIVATE:?}/core-extensions-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
baf203259ab80d14a89cea19399cfaa83d61a6869cdde0a574e94c5b9bee8eca  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for file in compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/*/php-8.4.29}.sha256; do
  if [ "$file" != "$manifest" ]; then
    awk '{print $2}' "$file"
  fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 160
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/ci")
from compare import validate

report = json.loads(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["auto_extensions"]
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print("Stock exits", Counter(row.get("stock_exit") for row in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Check the counts even on exit 0, which permits skips and unsupported cases.
Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error. The three unseeded random tests can change
the strict counts between runs.
