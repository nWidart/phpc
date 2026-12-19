# PHP 8.4.29 standard values

**157 of 160 tests matched stock in all three modes.** Stock PHP 8.4.29
met all 158 expectations it executed. `phpc run` matched stock on all 158.
The relocatable VM and linked embedded program each matched 157 on exit
status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure and two unsupported cases.
No cases were skipped, timed out, rejected or counted as expectation-only
matches. Pack diagnostics recorded no matches or differences.

| Directory | Selected | Strict passes |
| --- | ---: | ---: |
| `class_object` | 5 | 5 |
| `crypt` | 4 | 4 |
| `math` | 45 | 45 |
| `password` | 9 | 9 |
| `serialize` | 78 | 75 |
| `url` | 16 | 16 |
| `versioning` | 3 | 3 |

## Diagnostics

`serialize/006` declares a class, property and variables with ISO-8859-1
identifiers. Stock and run passed. Pack and embedded link each exited 1
with empty stdout and `phpc: invalid utf-8 sequence of 1 bytes from index 11`
on stderr. Neither target executed, so the case remains `FAIL`.

The driver marked two cases `UNSUPPORTED` before stock execution because
their INI values fall outside the embedded runtime profile:
`serialize/bug31402` sets `error_reporting=E_ALL` and
`serialize/unserialize_mem_leak` sets `report_memleaks=1`.

Six strict passes ended with exit 255 after an uncaught exception.
`serialize/bug67072` rejected unserialization of `SplFileObject`, before
any file access. `serialize/bug69152`, `bug69793` and `bug70963` assigned
invalid types to `Exception` properties. `serialize/bug71311` and
`bug71313` threw `UnexpectedValueException` for malformed `ArrayObject`
and `SplObjectStorage` payloads.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`7339e8f4ae7ac97a55ac6b713748094d94d7f099` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK for stock and all candidate modes on
macOS 27.2.1 arm64 with networking denied. The host ran other parity
jobs, and its load average was above 40, so this run gives no timing data.
The compiler revision was `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
Every whole-file SHA-256 matched the tagged blob, census inventory,
checkout and private report row. The manifest, checkout files, compiler
and SDK archive hashes matched before and after execution. The commands
below verify these inputs and the report's SDK fingerprint.

This local result measures observable behavior for the selected paths.
It does not establish native dispatch or change the published census.
Independent review, registration and Linux verification remain separate.
The 20% target requires 4,344 strict matches out of 21,720 release tests.

## Selection and manual review

I fixed the [manifest](php-8.4.29.sha256) before execution. The candidate
pool was the 294 `standard-values` paths listed by the coverage map in
#322 at `53a1c40`. They are previously unmeasured tests under
`ext/standard/tests/` in `class_object`, `crypt`, `math`, `password`,
`serialize`, `url` and `versioning`. I checked every pool hash against
the [inventory](../../census/README.md#verify-the-inventory) at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). None was in the
[registered selections](../../census/README.md#twenty-six-report-snapshot)
or another local shard manifest.

1. Exclude the 5 paths marked `blocked` by the map: `POST` input, the
   `gmp` and `zend_test` extensions, and unsupported serializer INI keys.
2. Exclude every path whose sections include `SKIPIF` or `EXTENSIONS`,
   because its result depends on the platform or extension set.
3. Exclude every path flagged for filesystem, include, network, process,
   clock or memory use. 181 paths remain. Each has only `TEST`, an
   optional `INI`, `CREDITS` or `DESCRIPTION`, `FILE` and one expectation.
4. Read all 181 programs and defer the 14 below.
5. Keep the 160 paths whose `FILE` section has at most 1,536 bytes,
   counting line endings. This drops 7 longer programs: `class_object/is_a`,
   `math/pow`, `password/password_needs_rehash`, `serialize/bug65806`,
   `serialize/bug78438`, `url/base64_decode_basic_002` and
   `versioning/version_compare`.

These deferrals happened before execution. They do not count as driver
skips. Names omit the `.phpt` suffix.

| Reason | Cases |
| --- | --- |
| Lists the runtime's built-in classes, interfaces or traits | `class_object/get_declared_classes_basic_001`, `class_object/get_declared_interfaces_basic_001`, `class_object/get_declared_traits_basic_001` |
| Reports the SAPI name or build version | `versioning/php_sapi_name`, `versioning/phpversion` |
| Evaluated PHP source | `serialize/bug62836_1`, `serialize/bug62836_2`, `serialize/serialization_objects_005` |
| Heap spraying or allocator address reuse | `serialize/bug62373`, `serialize/bug68976`, `serialize/bug70172`, `serialize/bug70172_2`, `serialize/bug70436` |
| Serializes the global symbol table | `serialize/serialize_globals_var_refs` |

I read every selected program and checked its dependencies. All use fixed
data and built-ins or classes defined in the same file. None needs an
external fixture, filesystem, network, subprocess or additional extension.
The 42 `INI` sections set only `precision`, `serialize_precision`,
`error_reporting` or `report_memleaks`. The expectations are 102 `EXPECT`,
57 `EXPECTF` and one `EXPECTREGEX`.

The path in `serialize/bug67072` is only payload data, because
unserialization fails before any file is opened. Malformed payloads with
huge declared lengths or element counts in `serialize/bug69139`,
`bug74614` and `unserialize_large` are rejected as malformed. The `crypt`
and `password` cases use fixed salts and hashes. Every bcrypt computation
uses a cost of at most 7, and higher costs are rejected. Self-references
in the `serialization_*` cases go through recursion-aware dumps.

The cases cover trigonometric and logarithmic edge values at fixed
precision, rounding modes and `number_format` separators, base64 and
`parse_url` edge cases, bcrypt salt and cost validation, and
`version_compare` limits. The serializer cases cover references, nested
containers, magic methods, `Serializable`, malformed input and the
`allowed_classes` option.

## Reproduce offline

Run in Bash from the repository root with the driver and census
registry at the revision above on macOS with Python 3.9+, Git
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
scratch=$(mktemp -d /private/tmp/standard-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/standard-values/php-8.4.29.sha256
report="${PRIVATE:?}/standard-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
17ea859fa54af8bd09d0b7477c12f933c2e7c30530136acf9a6bb1637672cc2b  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, inventory, reviewed

version = "8.4.29"
pins = inventory(Path(sys.argv[1]), version)
claimed = {p for name in SELECTIONS for p in reviewed(name, version, pins)}
paths = [line.split("  ")[1] for line in Path(sys.argv[2]).read_text().splitlines()]
if len(set(paths)) != 160 or claimed.intersection(paths):
    sys.exit("Duplicate or already registered path")
if "".join(f"{pins[p]}  {p}\n" for p in sorted(paths)) != Path(sys.argv[2]).read_text():
    sys.exit("Manifest differs from inventory")
PY
(cd "$PHP_SRC" && shasum -a 256 -c "$OLDPWD/$manifest")

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$manifest")
test "$#" -eq 160
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$OLDPWD/$manifest")
python3 -B - "$manifest" "$report" <<'PY'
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
argument or preflight error.
