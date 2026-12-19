# PHP 8.4.29 property hooks and asymmetric visibility

**89 of 147 tests matched stock in all three modes.** Stock PHP met all
147 expectations and `phpc run` matched all 147. VM packaging and embedded
linking rejected the same 58 programs before execution. The driver exited 1.
All 58 remain strict failures. There were no skips, unsupported tests,
timeouts, signals or expectation-only matches.

| Directory | Strict passes with exit 0 | Strict passes with exit 255 | Failed before both targets ran |
| --- | ---: | ---: | ---: |
| `asymmetric_visibility/` | 11 | 0 | 13 |
| `property_hooks/` | 70 | 8 | 45 |

The eight passing error cases in `property_hooks/` were `bug007`, `bug008`,
`gh15140`, `interface`, `interface_get_set_readonly`, `interface_not_implemented`,
`traits_abstract` and `traits_conflict` (omit `.phpt`). Both targets executed
and matched stock on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). These cases include
reference assignment, writing a virtual property and class composition errors.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran offline on macOS 27.2.1
arm64 with the full `phpc-8.4.29-darwin-aarch64-v2` SDK, PHP 8.4.29 NTS
and compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
Whole-file SHA-256 values matched the tagged blobs, inventory, checkout
and report rows. The manifest, checkout files, compiler and SDK archive
verified before and after the run. The commands below include the hashes
for the manifest, binaries and SDK metadata.

This local comparison does not establish native dispatch. Registration
and Linux validation await independent review. The published census stays
unchanged. The 20% target requires 4,344 strict matches in 21,720 paths.

## Failures before execution

All 58 stock runs exited 255. Each `pack` diagnostic matched stock exactly,
including exit status and both streams. No VM bundle remained. Each embedded
link exited 255 with the same reported fatal error on stdout and empty
stderr. The driver records only the first 300 bytes per build stream.
Both modes failed, so none qualify for the VM-only `EXPECTED_REJECTION`
verdict. Examples include missing types for asymmetric visibility,
duplicate hooks and narrowing the accepted setter type.

These are all failed paths under `Zend/tests/`, grouped by directory.
Append `.phpt` to each name.

**`asymmetric_visibility/` (13)**

`cpp_no_type`, `cpp_wider_set_scope`, `decrease_scope_private_protected`,
`duplicate_modifier`, `duplicate_modifier_2`, `no_type`,
`override_private_public`, `override_protected_private`,
`override_public_private`, `override_public_protected`, `static_props`,
`virtual_get_only`, `virtual_set_only`

**`property_hooks/` (45)**

`abstract_get_set_readonly`, `abstract_hook_in_non_abstract_class`,
`abstract_hook_not_implemented`, `abstract_prop_final`,
`abstract_prop_not_implemented`, `abstract_prop_without_hooks`, `bug003`,
`bug004`, `default_on_virtual`, `default_on_virtual_with_inheritance`,
`duplicate_hook`, `final`, `final_private_prop`, `final_prop`, `final_prop_2`,
`gh15419_1`, `gh15419_2`, `interface_explicit_abstract`, `interface_final_hook`,
`interface_final_prop`, `interface_invalid_explicitly_abstract`,
`interface_not_public`, `invalid_abstract_body`, `invalid_abstract_final`,
`invalid_abstract_indirect`, `invalid_abstract_indirect_2`,
`invalid_abstract_private`, `invalid_empty_hooks`, `invalid_final_private`,
`invalid_hook_visibility`, `invalid_static`, `invalid_static_prop`,
`no_get_parameters`, `override_attribute_fail`, `parent_get_not_in_class`,
`parent_get_rw`, `parent_in_different_hook`, `parent_in_different_property`,
`parent_outside_property`, `private_prop_final_hook`, `readonly`,
`type_compatibility_invalid`, `type_compatibility_invalid_2`, `unknown_hook`,
`unknown_hook_private`

## Selection and manual review

I froze the [147 pins](php-8.4.29.sha256) before execution. The
[release inventory](../../census/README.md#verify-the-inventory) for
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`)
contains 241 paths under these two directories in `Zend/tests/`.

| Directory | Total | Already claimed | Over 515 bytes | Reviewed | Deferred after review | Selected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `asymmetric_visibility/` | 40 | 2 | 13 | 25 | 1 | 24 |
| `property_hooks/` | 201 | 26 | 40 | 135 | 12 | 123 |

I excluded the union of the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
[Upstream](../../upstream/php-8.4.29.sha256) owns two visibility and three
hook cases. [Zend objects](../zend-objects/php-8.4.29.sha256) owns another
23 hook cases. No other manifest claimed a selected path. The whole-file
limit of 515 bytes kept manual review to 160 cases. I read each executable
section and checked dependencies, then kept all remaining paths in inventory
order after the following deferrals. Names omit `.phpt` and belong to
`property_hooks/` except for the first row.

| Deferred cases | Reason |
| --- | --- |
| `asymmetric_visibility/ast_printing` | Changes assertion settings and depends on assertion compilation. |
| `gh15187_1`, `gh15187_2`, `gh15456`, `gh16040`, `gh17234` | Crash, use-after-free or engine assertion regressions. |
| `gh16185`, `gh16185_002`, `gh17200` | Separate iterator and property offset regression review, including the readonly variant. |
| `oss-fuzz-382922236`, `oss_fuzz_403308724` | Fuzzer regressions involving dynamic properties and nested anonymous classes. |
| `gh25265` | Requires DOM and an internal class with virtual properties. |
| `set_value_parameter_type_variance_004` | Registers an autoloader and includes a separate class declaration from the adjacent `.inc` file. |

Every pin has one `TEST` and one `FILE`, with 72 `EXPECT` and 75 `EXPECTF`.
The only additional section is a non-executable `DESCRIPTION` in
`interface_get_set_readonly`. The programs use fixed inputs and built-in
facilities including Reflection. The generator yields three values, the
closure case calls its returned closure once, and `foreach_002` adds a
single named property. No external fixtures, filesystem operations,
subprocesses or network access are required.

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
scratch=$(mktemp -d /private/tmp/property-hooks.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/property-hooks/php-8.4.29.sha256
report="${PRIVATE:?}/property-hooks.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
e4eafadc71e8c1b6a3655f12938eb9574bc2f2a1ebe6af66c0b3cfc95ecba577  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/inventory" "$scratch/pins" <<'PY'
import sys
sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, reviewed

inventory = {p: h for h, p in map(str.split, open(sys.argv[1]))}
cases = {p for h, p in map(str.split, open(sys.argv[2]))}
if len(cases) != 147:
    sys.exit("Unexpected pin count")
for name in SELECTIONS:
    if name != "property-hooks" and cases.intersection(reviewed(name, "8.4.29", inventory)):
        sys.exit(f"Overlap with {name}")
PY

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 147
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
