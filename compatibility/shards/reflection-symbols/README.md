# Reflection of classes, functions and parameters on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 103 distinct paths at php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Each
SHA-256 covers the complete PHPT and matches both the [release
inventory](../../census/README.md#verify-the-inventory) and the checkout.
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**102 of 103 tests passed all three comparisons.** Stock PHP 8.4.29 NTS
met every expectation and `phpc run` matched all 103. The relocatable VM
and linked embedded executable each ran all 103 and matched the same 102.
The [driver](../../phpt.py) exited 1. There were no skips, unsupported
cases, timeouts, pack rejections or link failures.

The one strict failure was `ReflectionFunction_getFileName.002.phpt`.
Both targets first differed from stock at stdout byte 7 (zero-based).
The first `var_dump` printed `string(119)` on stock and `string(48)` on
both targets. The stock length depends on the temporary directory.
The virtual name `/__phpc__/ReflectionFunction_getFileName.002.php` is
48 bytes. The [driver's path translation](../../README.md#reading-results)
replaces the virtual root in output but preserves the printed length.
Both targets matched exit 0 and stderr. The `%d` placeholder in `EXPECTF`
accepts either length, so the verdict is `EXPECTATION_MATCH`. This counts
as one tested difference and earns no strict pass.

Four strict passes reproduced stock exit 255 and its fatal diagnostic.
Cloning a ReflectionClass or XMLWriter fails in `ReflectionClass_CannotClone_basic`
and `ReflectionClass_isCloneable_001`. Calling an instance method statically
fails in `ReflectionClass_getName_error1` and `ReflectionClass_isIterateable_001`.
The other 99 tests exited 0 on stock.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`639a03691c67b79dd2d63d1bae358fa48ea0227f`, the frozen compiler at
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The manifest, compiler and
archive hashes below matched before and after the run. The report's SDK
fingerprint matched the [six earlier reports](../../census/README.md#reproduce-the-frozen-import).
The result measures agreement on these inputs only. It cannot establish
native execution or coverage of reflection as a whole.

## Selection and review

The rule and manifest were frozen before execution. Of 453 PHPTs directly
under `ext/reflection/tests/`, take the three case-sensitive filename
prefixes below. Remove paths in the six earlier selections, then limit
manual review to whole files of at most 2,048 bytes including expectations.
Keep every remaining path in inventory order except the six deferrals below.

| Filename prefix | Candidates | Already claimed | Over 2 KiB | Reviewed | Deferred after review | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ReflectionClass_` | 92 | 6 | 16 | 70 | 2 | 68 |
| `ReflectionFunction_` | 21 | 0 | 0 | 21 | 3 | 18 |
| `ReflectionParameter_` | 19 | 0 | 1 | 18 | 1 | 17 |
| Total | 132 | 6 | 17 | 109 | 6 | 103 |

[Upstream](../../upstream/php-8.4.29.sha256) already owns
`ReflectionClass_getConstant_typed.phpt`. [Stdlib](../../stdlib/upstream.sha256)
owns the same prefix with suffixes `FileInfo_basic`, `getInterfaceNames_basic`,
`isAnonymous`, `isSubclassOf_error1` and `newInstanceArgs_002`. No paths
matched Zend calls, standard arrays, standard strings or Zend objects.

I reviewed all sections of the 109 candidates and the single included file.
These six cases were set aside before running the driver.

- `ReflectionClass_getDocComment_001` and `ReflectionFunction_getDocComment.001`
  require `opcache.save_comments=1`. `ReflectionFunction_isDisabled_basic`
  requires `disable_functions=is_file`. The [embedded INI checks](../../phpt.py)
  reject both directives. Removing them would change the tests.
- `ReflectionClass_isSubclassOf_error2` reads `SKIP_PRELOAD` in `SKIPIF`
  and enumerates anonymous classes. Its result depends on preload state.
- `ReflectionFunction_getFileName.001` includes `included4.inc`, which
  prints file and line information and defines a function. Its bytes fall
  outside the PHPT digest and the census excludes external fixtures.
- `ReflectionParameter_isDefault` checks declared and dynamic properties
  through `ReflectionObject` and `ReflectionProperty`, despite its name.

Each pin contains `TEST`, `FILE` and either `EXPECT` (66) or `EXPECTF` (37).
There are 48 `CREDITS` sections and three `EXTENSIONS` sections. The two
class extension lookups reflect DOMDocument. The cloneability test uses
SimpleXML with a literal XML element and an unopened XMLWriter. All three
modules are in the full SDK. No selected program needs an external fixture,
setup, cleanup, network access, filesystem I/O or subprocess.

The prefixes describe filenames. For example, `ReflectionClass_isArray`
exercises deprecated parameter reflection. The selection also covers
visibility and inheritance, readonly modifiers, property hooks, closures
and their captured variables, reference parameters and default expressions.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](https://nwidart.github.io/phpc/guides/executable/)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/reflection-symbols.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/reflection-symbols/php-8.4.29.sha256
report="${PRIVATE:?}/reflection-symbols.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
f19f03e7b23eebba0bbbcc5548399e656d36b1ab13f6f83ac93fe6a14b265781  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 103
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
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
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"], row.get("expectations"))
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
