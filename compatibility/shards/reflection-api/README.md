# PHP 8.4.29 reflection APIs

**All 136 tests matched stock PHP 8.4.29 NTS in all three modes.**
Stock met every expectation. For each pin, `phpc run`, relocatable VM
and linked embedded execution matched the exit status, stdout and stderr
under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

Stock exited 0 in 109 cases. All 27 tests in `gh22905/` exited 255.
They check that diagnostics preserve embedded NUL bytes in names.
`Reflection_getAttributes.phpt` raises an uncaught `Error` when resolving
a missing attribute class. The other 26 raise `ReflectionException`.
All three modes reached these errors during execution. Successful exits
also include deprecations for `ReflectionParameter::getClass()`, passing
one argument to `ReflectionProperty::setValue()`, optional parameters
before required ones and an implicitly nullable intersection type.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK on macOS 27.2.1 arm64 for stock
and all three modes. The compiler revision was
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. The reproduction commands
below give SHA-256 values for the manifest, compiler, SDK archive and SDK
metadata. Each whole-file digest matched the tagged blob, census inventory,
checkout and corresponding report row. The compiler, SDK archive, manifest
and checkout hashes matched before and after execution.

These local results cover the selected programs only. They do not measure
native dispatch or memory safety. Independent review, registration and
Linux validation remain separate. The published census is unchanged.
The 20% target requires 4,344 strict matches among 21,720 PHPTs.

## Selection and manual review

The [inventory](../../census/README.md#verify-the-inventory) contains 520 PHPTs
under `ext/reflection/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). I used the following rule
before running any tests.

1. Subtract the [26 registered selections](../../census/README.md#twenty-six-report-snapshot)
   at `99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`. Upstream owns 2 paths,
   stdlib 8, reflection-symbols 103 and reflection-members 125. These
   238 paths are distinct, leaving 282. No other local shard claimed a pin.
2. Keep only files with exactly `TEST`, `FILE` and either `EXPECT` or
   `EXPECTF`, in that order. Exclude whole words `include`, `include_once`,
   `require` and `require_once` anywhere in the file, ignoring case.
   Set aside paths starting with `ReflectionExtension`, `ReflectionFiber`,
   `ReflectionGenerator`, `gh22681/` or `internal_parameter_default_value/`
   relative to the test directory. This leaves 187.
3. Review the 160 files at most 1,250 bytes long. The next file is 1,261
   bytes. I read each executable section and checked its dependencies.
   Defer the 24 cases below without replacements. Freeze the other 136
   in [inventory order](php-8.4.29.sha256). Names below omit `.phpt`.

| Reason | Deferred cases |
| --- | --- |
| Compares allocator usage | `ReflectionClassConstant_double_construct`, `ReflectionMethod_double_construct_closure` |
| Reads the clock or reports date configuration | `bug80299`, `026` |
| Autoloader uses eval, or constructs serialized reflection objects | `bug29268`, `bug76737` |
| Bypasses generator construction or unsets internal metadata | `bug64007`, `ReflectionClassConstant_unset_name` |
| Closure lifetime and repeated invocation crash regressions | `closures_003`, `closures_003_v1`, `closures_004`, `bug62384`, `bug74949` |
| Dynamic property access, invalid reads and type lifetime regressions | `property_hooks/bug_001`, `property_hooks/gh15718`, `bug40794`, `bug61388`, `bug78774`, `bug79820`, `bug80370` |
| Allocation and crash regressions involving construction or unresolved constants | `bug38217`, `bug42976`, `bug74673`, `bug81208` |

The pins use 89 exact expectations and 47 formatted expectations. The only
executable section is `FILE`. The inputs are local declarations, fixed
values and built-in SDK symbols. In particular, `013` and `019` inspect
`sleep` without calling it. The SPL autoloader in `bug26640` declares a
class inline. `bug62715` uses PDO as a type name without opening a connection.
The intersection type traversal visits a finite type tree and uses JSON
for boolean output. No fixture, network, subprocess or filesystem access
is required by the PHP programs.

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
scratch=$(mktemp -d /private/tmp/reflection-api.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/reflection-api/php-8.4.29.sha256
report="${PRIVATE:?}/reflection-api.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
520ba255431e76612b5f8a0231280af9dc87a90538102d6e60fa9d954146ccd3  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
base=99c3317fda68fa2eea4f5b5f2e7c0a5eda661971
git ls-tree -r --name-only "$base" compatibility/shards |
  grep '/php-8.4.29.sha256$' > "$scratch/registered"
test "$(wc -l < "$scratch/registered")" -eq 24
for file in compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 $(cat "$scratch/registered"); do
  git show "$base:$file"
done > "$scratch/manifests"
awk '{print $2}' "$scratch/manifests" > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 136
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
argument or preflight error.
