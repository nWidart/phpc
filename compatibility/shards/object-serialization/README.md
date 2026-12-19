# Object serialization and class inspection on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 87 distinct PHPTs from php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Each
SHA-256 covers the entire file. The tag blobs, [release inventory](../../census/README.md#verify-the-inventory)
and checkout agreed on every pin.

## Frozen SDK result

**All 87 tests passed all three comparisons.** Stock PHP 8.4.29 NTS met
all expectations. For each of the 56 serialization and 31 class inspection
tests, `phpc run`, relocatable VM execution and the linked embedded program
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported tests, timeouts,
pack rejections, link errors or expectation-only matches.

Stock exited 0 in 85 cases. Two tests reproduced fatal errors with exit
255 in all three modes. In `bug78638.phpt`, an anonymous class tries to
extend the final `__PHP_Incomplete_Class`. In `forward_static_call_002.phpt`,
a function calls `forward_static_call()` outside class scope. Both VM
bundles executed.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `119220217ddfbcbe7d8a23659d188b66b1f76120`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK. The manifest, compiler and archive
hashes below matched before and after execution. The SDK fingerprint
matched the [SPL collections run](../spl-collections/README.md).
These results measure agreement for this sample and build only. Native
dispatch was not measured. Census registration and Linux verification
remain separate follow-ups after independent review.

## Selection and review

I froze the selection before execution. Start with the direct PHPT children
of the two directories below under `ext/standard/tests/`, in inventory order.
Remove paths in the [twelve registered selections](../../census/README.md#twelve-report-snapshot).
For `serialize/` only, apply the case-sensitive filename filter below.
Limit manual review to files of at most 3,000 bytes including expectations.

| Directory | Total | Claimed | Outside filter | Over size limit | Reviewed | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `class_object/` | 46 | 0 | 0 | 6 | 40 | 9 | 31 |
| `serialize/` | 169 | 8 | 83 | 7 | 71 | 15 | 56 |
| Total | 215 | 8 | 83 | 13 | 111 | 24 | 87 |

Keep filenames starting with any of these prefixes. The bug ranges sample
older regressions and the 8xxxx series, leaving the cluster of memory
safety and stack exhaustion tests in the intervening range outside the run.

```text
__serialize_  bug1  bug2  bug3  bug4  bug5  bug60  bug61  bug62  bug63  bug64  bug8
gh19701  incomplete_class  overwrite_untyped_ref  ref_to_failed_serialize
serialization_objects_  sleep_  typed_property_  unserialize_allowed_classes_
unserialize_classes  unserialize_overwrite_  unserialize_ref_to_  unserialize_subclasses
```

Names below omit `.phpt`. [Stdlib](../../stdlib/upstream.sha256) owns
all eight overlaps, including `SplObjectStorage_object_reference`,
`__serialize_001`, `__serialize_006`, `counting_of_references`,
`serialization_objects_004`, `serialization_objects_incomplete`,
`unserialize_abstract_class` and `unserialize_extra_data_001`.

I read every section of the 111 candidates and checked their dependencies.
Remove only the following 24 after review.

| Cases | Reason for deferral |
| --- | --- |
| `get_declared_{classes,interfaces,traits}_basic_001` | Dumps the process-wide declaration list, which depends on loaded extensions. |
| `get_declared_{classes,interfaces,traits}_variation1`, `interface_exists_variation3`, `interface_exists_variation4`, `property_exists_variation1` | Autoload requires separate declarations in `AutoLoaded.inc`, `AutoInterface.inc`, `AutoTrait.inc` or `AutoTest.inc`. |
| `bug30234` | Autoload requires both `autoload_implements.inc` and `autoload_interface.inc`. |
| `bug23298`, `bug24063`, `bug31442`, `bug43614`, `bug46882` | Scalar precision, integer width or array keys only. |
| `bug25378`, `bug37947` | Malformed length crash regression and stack reallocation during wakeup on broken input. |
| `bug26762` | The skip guard depends on an ambient autoload class. |
| `bug31402` | The embedded profile accepts numeric error reporting levels and rejects the symbolic `E_ALL` setting. |
| `bug62373`, `bug81142` | Word-size-dependent allocation stress and an exact allocator delta. |
| `bug62836_1`, `bug62836_2` | Nested deserialization callbacks evaluate class declarations built from payload names. |
| `bug81111` | Uses the entry path for `SplFileInfo` and a path-dependent anonymous class name in a payload length. |

All 87 pins have `TEST` and `FILE`, with 51 `EXPECT` and 36 `EXPECTF`.
`get_object_vars_variation_004` requests JSON for an in-memory callback.
`serialization_objects_001` and `serialization_objects_003` set
`serialize_precision=100`. The only other section is `CREDITS` in `gh19701`.
No selected test needs a companion file, setup, cleanup, network, filesystem
access or subprocess.

The selected autoloaders print a name or throw. `serialization_objects_009`
evaluates a fixed empty class declaration. I decoded the three `bug49649`
literals and verified the same four scalar properties in each. Cycles use
small fixed graphs, and invalid formats use short literal inputs.
`unserialize_allowed_classes_option_invalid_array` passes `STDERR` as a
resource for type checking without writing to it.

## Reproduce offline

Use Bash from the repository root on macOS with Python 3.9+, Git
supporting `--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute
paths for `PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private
directory outside the repository). Verify the compiler build record before
setting the revision. Re-review the sources before changing any pins.

The following checks use the twelve selections at the driver revision
above. Keep the report private. The shell refuses to overwrite an existing
report and the sandbox denies network access to the driver and its children.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/object-serialization.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/object-serialization/php-8.4.29.sha256
report="${PRIVATE:?}/object-serialization.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
7f193f8a30bdde851e3dfdb9242131fa9977b924d21c2b0012a0872f93882701  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array,standard-strings,zend-objects,date-values,language-classes,reflection-symbols,spl-collections,standard-math,bcmath-values}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 87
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

sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate
from collections import Counter

report = decode(Path(sys.argv[2]).read_bytes())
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
print("Outcomes", Counter(classify(row) for row in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
