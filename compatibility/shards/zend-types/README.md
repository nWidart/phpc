# Parameter and return types on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 148 distinct paths under
`Zend/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
whole PHPT and matched the [release inventory](../../census/README.md#verify-the-inventory)
and the checkout. The two `variance/valid1.phpt` files under `dnf_types`
and `intersection_types` have identical bytes. The census counts both paths.

## Frozen SDK result

**145 of 148 paths passed all three comparisons.** Stock PHP 8.4.29 NTS
met every expectation and `phpc run` matched all 148. The relocatable VM
and linked embedded executable each ran all 148 and matched the same 145.
The [driver](../../phpt.py) exited 1. There were no skips, unsupported
cases, timeouts, pack rejections or link failures.

All three strict failures were closure dumps. Both targets matched the
stock exit and stderr but printed different string lengths on stdout.
The table gives the first differing byte (zero-based) for both targets
and the lengths in bytes printed by `var_dump`.

| Path under `Zend/tests/` | Exit | Byte | Closure field | Stock | VM and embedded |
| --- | ---: | ---: | --- | ---: | ---: |
| `return_types/011.phpt` | 0 | 92 | file | 83 | 17 |
| `return_types/012.phpt` | 0 | 97 | file | 83 | 17 |
| `type_declarations/callable_001.phpt` | 255 | 81 | name | 110 | 39 |

Stock lengths depend on the temporary directory. The other lengths reflect
the virtual filename, either alone or within the closure name. The
[driver's path translation](../../README.md#reading-results) replaces
`/__phpc__` in the output but preserves the printed length. The `%d`
placeholders accept both lengths. All three verdicts are `EXPECTATION_MATCH`
and earn no strict credit.

Stock exited 0 on 129 paths and 255 on 19. Of the 19, 18 passed strictly.
Fourteen are in `return_types` and cover invalid or missing returns, an
exception (`020`) and a second error during `finally` (`029`). The four
others are argument errors in `array_001`, `inexistent_class_hint_with_scalar_arg`
and `scalar_constant_defaults_error`, and a late static return type error
in `static_type_trait`. The remaining exit 255 is the invalid callable
case in the table.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`119220217ddfbcbe7d8a23659d188b66b1f76120`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The pins, compiler and archive
matched the hashes below before and after the run. The SDK fingerprint
matched the [frozen census](../../census/README.md#reproduce-the-frozen-import).
The result measures agreement on this build and sample only. It does
not establish native dispatch. Registration and Linux verification await
independent review.

## Selection and review

I froze the rule and manifest before execution. Start with both directories
recursively in inventory order. Apply these exclusions from top to bottom,
counting each path only once.

| Step | return_types | type_declarations |
| --- | ---: | ---: |
| Tracked PHPTs | 89 | 460 |
| Already in the [twelve selections](../../census/README.md#twelve-report-snapshot) | 1 | 31 |
| Direct filenames starting with `typed_properties_` or `typed_class_constants_` | 0 | 119 |
| Parse or fatal diagnostic filter | 37 | 162 |
| General `type_declarations/variance/` subtree | 0 | 20 |
| Other property filenames | 0 | 5 |
| `EXTENSIONS` or `SKIPIF` section | 2 | 8 |
| Separate include file | 2 | 8 |
| **Reviewed in full** | **47** | **107** |
| Deferred after review | 2 | 4 |
| **Pinned** | **45** | **103** |

[Upstream](../../upstream/php-8.4.29.sha256) owns `generators003.phpt` and
`scalar_weak_reference.phpt`. [Zend objects](../zend-objects/php-8.4.29.sha256)
owns `typed_properties_001.phpt` through `typed_properties_030.phpt`.
The other ten selections have no paths here.

To focus on executable cases, exclude files with a line matching the
case-sensitive Python regex `^(Fatal error: (?!Uncaught)|Parse error: )`.
This retains uncaught runtime exceptions. Keep variance tests nested under
specific composite types. The other property filenames begin with
`mixed_property_` or are `incdec_prop.phpt` and `prop_ref_assign.phpt`.
The section filter sets aside four tests requiring `zend_test`, two requiring
mbstring with `zend.multibyte` outside the embedded profile, and four gated
on integer width. Exclude files containing the word `require` or `include`
(including the `_once` forms) because the required files fall outside the pins.

I inspected every section and dependency of the 154 remaining candidates.
Two return tests, `inheritance007` and `inheritance009`, set
`opcache.enable_cli=1`, which the [embedded driver](../../phpt.py) rejects.
Four tests address properties alone and were also deferred. These are
`dnf_types/variance/valid4`, `intersection_types/variance/valid4`,
`intersection_types/typed_reference` and
`iterable/iterable_alias_redundancy_object_variance` (suffixes omitted).

Each pin has `TEST`, `FILE` and either `EXPECT` (81) or `EXPECTF` (67).
The only other section sets `zend.assertions=1` in `types_in_ast`.
The programs use SDK facilities including SPL, Reflection and JSON.
The scalar matrices open a read-only literal `data:` stream to supply a
resource. The autoloader in `union_types/multiple_classes` only prints a
class name. One DNF test evaluates a fixed abstract class declaration.
The strict and weak union matrices each generate closures from nine fixed
type strings and call each with 14 local values. No pin needs external
input, a separate fixture, filesystem access, networking or subprocesses.

## Reproduce offline

Use Bash from the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute paths for
`PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified compiler),
`PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private directory
outside the checkout). Verify the compiler revision against the build record.
Review every section again before changing any pins.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/zend-types.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-types/php-8.4.29.sha256
report="${PRIVATE:?}/zend-types.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
750b73d4be59153966184b6a35e82606152b4438f7afa8d4d63085cb5f2e7e4d  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, inventory, reviewed

src = Path(sys.argv[1]).resolve()
pins = inventory(src, "8.4.29")
claimed = set()
for name in SELECTIONS:
    if name != "zend-types":
        claimed.update(reviewed(name, "8.4.29", pins))
for line in Path(sys.argv[2]).read_text().splitlines():
    digest, path = line.split("  ")
    if path in claimed or pins.get(path) != digest or (src / path).resolve() != src / path:
        sys.exit(f"Invalid or overlapping pin: {path}")
    claimed.add(path)
PY
(cd "$PHP_SRC" && shasum -a 256 -c "$OLDPWD/$manifest")

# The verified manifest uses simple relative paths without spaces.
set -- $(awk '{print $2}' "$manifest")
test "$#" -eq 148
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
sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate

report = decode(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["auto_extensions"]
        or report["local"] or report["files"]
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
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Driver exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error. Inspect all counts even on exit 0, which
permits skips and unsupported cases. Keep raw JSON and diagnostics private.
