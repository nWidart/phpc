# Reflection of members, constants and metadata on PHP 8.4.29

**121 of 125 tests matched stock in all three modes.** Stock PHP 8.4.29
NTS met every expectation. `phpc run` matched all 125. The relocatable VM
and linked embedded executable each ran all 125 and matched the same 121.
The [driver](../../phpt.py) exited 1. There were no skips, unsupported
cases, timeouts, pack rejections or link failures.

## Four differences in reflected string lengths

Both targets first differed from stock at the same stdout byte in each
case. The table shows the first differing `var_dump` length in bytes.
All four cases matched exit 0 and stderr. Their `EXPECTF` patterns allow
either length, so each earns `EXPECTATION_MATCH` and counts as one strict
failure. Test names omit `.phpt`.

| Test | Value dumped | First byte offset (zero-based) | Stock | VM | Embedded |
| --- | --- | ---: | ---: | ---: | ---: |
| `ReflectionMethod_basic2` | Inherited method description | 99 | 182 | 111 | 111 |
| `ReflectionMethod_basic4` | Method filename | 100 | 108 | 37 | 37 |
| `ReflectionMethod_tentative_return_type` | Overriding method description | 388 | 422 | 351 | 351 |
| `ReflectionObject_FileInfo_basic` | Class filename | 7 | 116 | 45 | 45 |

The stock working directory was 71 bytes longer than the virtual root
`/__phpc__`. The two method descriptions also include source paths.
The [driver translates the path](../../README.md#reading-results) after
PHP has printed the length. The difference depends on the temporary
directory, as in the [earlier filename case](../reflection-symbols/README.md#frozen-sdk-result).

Stock exited 0 in 119 cases. All six expected fatal errors matched stock
exit 255 and both output streams in every mode.

- `ReflectionAttribute_newInstance_exception` throws from the attribute
  constructor. `ReflectionClassConstant_basic1` requests a missing constant.
- `ReflectionMethod_invokeArgs_error1` and `ReflectionMethod_invoke_error2`
  call a method without its two required arguments.
- `ReflectionObject_getName_error1` calls an instance method statically.
  `ReflectionObject_isSubclassOf_error` names a missing class.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, driver revision
`119220217ddfbcbe7d8a23659d188b66b1f76120`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The manifest, checkout pins,
compiler and archive matched their hashes before and after the run.
The SDK fingerprint below matches [SPL collections](../spl-collections/README.md).
The result measures this build and sample only. It establishes neither
native dispatch nor Linux parity. Census registration awaits independent review.

## Selection and review

The rule and [manifest](php-8.4.29.sha256) were frozen before execution.
Start with the 453 PHPTs directly under `ext/reflection/tests/` at php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Match
the case-sensitive filename prefixes below. Remove paths in the
[twelve registered selections](../../census/README.md#twelve-report-snapshot)
and the deferrals listed below. Keep the remaining paths in
[release inventory](../../census/README.md#verify-the-inventory) order.
Each SHA-256 covers the entire PHPT and matched the tag and checkout.

| Filename prefixes | Matched | Already claimed | Reviewed | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ReflectionMethod`, `ReflectionProperty`, `ReflectionObject` | 79 | 0 | 79 | 5 | 74 |
| `ReflectionClassConstant`, `ReflectionConstant`, `ReflectionEnum`, `ReflectionAttribute` | 33 | 4 | 29 | 6 | 23 |
| `ReflectionReference`, `ReflectionNamedType`, `Reflection_`, `ReflectionParameter_isDefault` | 6 | 0 | 6 | 0 | 6 |
| `abstract_`, `asymmetric_`, `constructor_`, `default_`, `final_`, `internal_`, `iterable_`, `new_in_`, `property_`, `readonly_`, `reflectionclass_`, `static_`, `traits` | 24 | 0 | 24 | 2 | 22 |
| Total | 142 | 4 | 138 | 13 | 125 |

[Upstream](../../upstream/php-8.4.29.sha256) owns
`ReflectionClassConstant_isEnumCase`. [Stdlib](../../stdlib/upstream.sha256)
owns `ReflectionAttribute_constructor_001`, `ReflectionClassConstant_getValue_typed`
and `ReflectionEnum_getCases`. No other registered selection overlaps.
[Reflection symbols](../reflection-symbols/README.md#selection-and-review)
left `ReflectionParameter_isDefault` for property review. It checks declared
and dynamic properties through ReflectionObject and ReflectionProperty.
Names here omit `.phpt`.

I read all sections and checked dependencies for the 138 unclaimed files.
I set aside these 13 before running the driver.

- `ReflectionConstant_dump`, `ReflectionConstant_getName`,
  `ReflectionConstant_getValue`, `ReflectionConstant_isDeprecated`,
  `internal_property_union_type` and `internal_static_property` need
  constants or properties from `zend_test`, absent from this SDK.
- `ReflectionMethod_getDocComment_basic`, `ReflectionMethod_getDocComment_property_list`,
  `ReflectionProperty_basic2` and `ReflectionProperty_getDocComment_basic`
  require `opcache.save_comments=1`. The [embedded profile](../../phpt.py)
  rejects that directive.
- `ReflectionClassConstant_double_construct` and
  `ReflectionMethod_double_construct_closure` require identical allocator
  readings before and after 1,000 constructor calls. These depend on
  memory accounting in each process.
- `ReflectionClassConstant_unset_name` removes an internal reflector's
  name and then uses the damaged object. Upstream describes this as a
  crash check with unspecified behavior.

All 125 pins have one executable `FILE` section. They have 85 `EXPECT`,
40 `EXPECTF` and six optional `CREDITS` sections in addition to `TEST`.
There are no external fixtures, setup scripts or cleanup steps. The
programs need no filesystem I/O, network access or subprocesses.
`ReflectionMethod_tentative_return_type` inspects date and SPL signatures
without opening a directory or reading the clock. `ReflectionConstant_double_construct`
uses equal bounds for each `mt_rand` call, fixing the names to C1 and C2.
`ReflectionReference` compares IDs only within one process.
`ReflectionReference_errors` tests rejection of a fixed serialized
ReflectionReference with no properties.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](../../../website/src/content/docs/guides/executable.md)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~sh
set -euC
set -o pipefail
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/reflection-members.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/reflection-members/php-8.4.29.sha256
report="${PRIVATE:?}/reflection-members.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
fdb6b221d69cb8dbe994c216ac9528a6833b1e08bb924c7a8774dcb275a10510  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
claims=(compatibility/upstream/php-8.4.29.sha256 compatibility/stdlib/upstream.sha256)
for name in zend-calls standard-array standard-strings zend-objects date-values \
            language-classes reflection-symbols spl-collections standard-math bcmath-values
do
  claims+=("compatibility/shards/$name/php-8.4.29.sha256")
done
awk '{print $2}' "${claims[@]}" > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 125
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/ci")
from compare import validate

report = json.loads(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (report["version"] != "8.4.29" or report["local"] or report["files"]
        or sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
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
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
