# Zend enums and attributes on PHP 8.4.29

**123 of 144 tests matched stock in all three modes.** Stock PHP met all
144 expectations. `phpc run` matched all 144. The relocatable VM and linked
embedded program each ran and matched 123. The remaining 21 failed during
packing and linking. The [driver](../../phpt.py) exited 1.

| Area | Strict pass, exit 0 | Strict pass, exit 255 | Pack and link failed | Selected |
| --- | ---: | ---: | ---: | ---: |
| Attributes | 12 | 0 | 7 | 19 |
| Enums | 81 | 30 | 14 | 125 |
| Total | 93 | 30 | 21 | 144 |

A strict pass matches the stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). Stock exited 255
on 51 tests. All three modes reproduced 30 of those errors during execution,
including forbidden magic methods, trait conflicts and attempts to implement
`Serializable`. There were no skips, unsupported cases, expectation-only
matches, signals or timeouts.

## Compile diagnostics

For each of the 21 failures below, packing exited 255 without a bundle
and matched stock on both output streams and exit status
(`pack_diagnostic=MATCH`). Embedded linking also exited 255. Neither target
executed. The [verdict rules](../../verdicts.py) require the other modes
to pass for `EXPECTED_REJECTION`. These rows remain `FAIL` and count as
`harness_error` under the [census rules](../../census/README.md#read-the-counts).
Names in both directories omit `.phpt` and preserve upstream spelling.

| Diagnostic | Paths under `Zend/tests/attributes/` |
| --- | --- |
| Invalid target or repetition | `008_wrong_attribution`, `024_internal_target_validation`, `025_internal_repeatable_validation` |
| Invalid constant expression, dynamic class name or unpacking | `010_unsupported_const_expression`, `018_fatal_error_in_argument`, `026_unpack_in_args` |
| Parse error on a variable name | `019_variable_attribute_name` |

| Diagnostic | Paths under `Zend/tests/enum/` |
| --- | --- |
| Missing value or invalid expression | `backed-int-case-without-value`, `backed-int-const-invalid-expr` |
| Invalid backing type | `backed-invalid`, `backed-type-no-union` |
| Case outside an enum or write to a temporary expression | `case-in-class`, `no-unsed-value` |
| Declared properties | `no-name-property`, `no-properties`, `no-static-properties`, `no-value-property` |
| Values on unbacked cases | `non-backed-enum-with-expr-value`, `non-backed-enum-with-int-value`, `non-backed-enum-with-invalid-value`, `non-backed-enum-with-string-value` |

## Frozen SDK

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`119220217ddfbcbe7d8a23659d188b66b1f76120` and compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Stock, run and VM used
the PHP 8.4.29 NTS CLI from `phpc-8.4.29-darwin-aarch64-v2`. Embedded
used the same SDK with its full registry. The report matched the
[frozen SDK fingerprint](../../census/README.md#reproduce-the-frozen-import)
and every pin. The manifest, compiler and archive hashes below matched
before and after execution.

This sample measures observable behavior on this build. It establishes
neither native dispatch nor warm OPcache behavior, including for `gh8418`.
The 123 strict matches await independent review and registration toward
the 2,172 of 21,720 target. This snapshot leaves the published census
unchanged and makes no Linux claim.

## Selection and review

The [manifest](php-8.4.29.sha256) reserves 144 distinct paths at php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Each
SHA-256 covers the entire PHPT. I checked the checkout bytes against the
tag blobs through the [release inventory](../../census/README.md#verify-the-inventory)
and froze the manifest before execution. No result changed the selection.

Start with all PHPTs directly in the two directories below, in inventory
order. Remove paths in the [twelve registered selections](../../census/README.md#twelve-report-snapshot).
Limit manual review to files of at most 1,024 bytes including expectations
to stay within the 160-test review budget. Remove the twelve deferrals
below. Keep all other cases, including syntax errors and fatal diagnostics.

| Directory | In tag | Claimed | Over 1 KiB | Reviewed | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Zend/tests/attributes/` | 35 | 2 | 12 | 21 | 2 | 19 |
| `Zend/tests/enum/` | 140 | 2 | 3 | 135 | 10 | 125 |
| Total | 175 | 4 | 15 | 156 | 12 | 144 |

[Upstream](../../upstream/php-8.4.29.sha256) owns `007_self_reflect_attribute`
and `015_property_group` in attributes and `backed-from` and
`backed-int-const-expr` in enum. The other eleven selections had no overlap.

I read every section of all 156 candidates and the single included file.
I deferred these cases before running the driver.

- The full SDK lacks `zend_test`, and embedded mode cannot load the shared
  module. It is required by `attributes/016_custom_attribute_validation`
  and seven enum tests, `comparison-internal`, `implements-internal`,
  `instanceof-backed-enum`, `instanceof-unitenum`, `internal_enums_strict_types`,
  `no-clone-internal` and `no-dynamic-properties-internal`.
- `attributes/030_strict_types` loads `030_strict_types.inc` to declare the
  strict use site. Its bytes fall outside the PHPT digest and the census
  excludes external fixtures.
- `enum/ast-dumper` needs active assertions to generate its output but
  leaves the setting implicit. `enum/cases-refcount` and
  `enum/unserialize-refcount` require exact internal reference counts
  and string interning in the debug dump.

Every pin has only `TEST`, `FILE` and one expectation (85 `EXPECT`, 59
`EXPECTF`). The SDK supplies Reflection, SPL and date. `029_reflect_internal_symbols`
reflects `DateTime` without reading a clock. The autoloader in `enum_exists`
declares an enum inline. In `unserialize-autoload-nested` it evaluates
only two fixed declarations. All serialized inputs are literals or
produced in memory by the test. `magic-constants` prints the staged
filename without opening it. No selected program needs external data,
filesystem I/O, network access, subprocesses, setup or cleanup.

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
scratch=$(mktemp -d /private/tmp/zend-enums.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-enums/php-8.4.29.sha256
report="${PRIVATE:?}/zend-enums.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
2981783df9e6269353472ad8ea2fbffba53f315d4677dba3af18ffae3efcb78d  $manifest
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
test "$#" -eq 144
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

sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate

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
print("Outcomes", Counter(map(classify, rows.values())))
for name, row in rows.items():
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"], row.get("pack_diagnostic"))
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
