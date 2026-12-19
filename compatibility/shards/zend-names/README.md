# PHP 8.4.29 namespaces and constants

**113 of 145 tests matched stock in all three modes.** Stock PHP met all
145 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed the same 113 tests. All 113
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 32 strict failures. No cases were skipped,
unsupported by the driver, timed out or counted as expectation-only matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: |
| 0 | 99 | 98 | 1 |
| 255 | 46 | 15 | 31 |

## Diagnostics

For 31 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 31 remain
`FAIL`. The table lists stems under `Zend/tests/` and uses inclusive ranges.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error (15) | `lsb_008`, `lsb_009`, `namespace_name_namespace_start`, `namespaced_name_whitespace`, `ns_088`, `ns_094`, `ns_096`, `ns_trailing_comma_error_01` through `08` |
| Invalid class or constant reference (5) | `constant_expressions_dynamic_class_name_error`, `constant_expressions_static_class_name_error`, `lsb_006`, `lsb_007`, `self_class_const_outside_class` |
| Declaration or import conflict (4) | `ns_029`, `ns_030`, `ns_075`, `use_late_binding_conflict` |
| Invalid namespace name, placement or syntax (7) | `namespace_name_namespace`, `ns_068`, `ns_079`, `ns_081`, `ns_083`, `ns_084`, `ns_087` |

The remaining failure was `ns_080`. Stock and run printed `hi` and exited 0.
Pack and embedded link both exited 1 with empty stdout and
`phpc: cannot pack __halt_compiler() payloads` on stderr. This rejection
does not enter the driver's exit-255 diagnostic comparison.

The 15 strict passes with exit 255 exercised errors during execution.
They covered missing classes, methods and functions (`ns_004`, `ns_038`,
`ns_092`), constructor type errors (`ns_071`, `ns_072`) and undefined
constants (`ns_041`, `ns_057`, `ns_058`, `ns_077_1` through `ns_077_5`,
`ns_077_7`, `ns_077_8`).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. The 20% target
requires 4,344 strict matches among 21,720 paths. These comparisons do
not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Of the direct PHPT children of `Zend/tests/`, 185 basenames matched
`^(ns_|namespace|const|use_|lsb_|self_)`. Excluding 13 matching the following
expression left 172. Both matches are case-insensitive.

```text
array|offset|assign|isset|unset|list|foreach|key|dim|function|arg|call|closure|variadic|param|reference|method|ref_
```

Among the [26 registered selections](../../census/README.md#twenty-six-report-snapshot),
only [Zend exceptions](../zend-exceptions/php-8.4.29.sha256) overlapped, on
`constant_expressions_exceptions_001.phpt`. I found no other claims in the
local shard manifests. I deferred the following 26 paths before execution
and kept all 145 remaining paths in inventory order. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Additional include or require fixtures | `constant_expressions_exceptions_002`, `ns_022`, `ns_027`, `ns_028`, `ns_065`, `ns_066`, `ns_067`, `ns_069`, `use_no_file_conflict` |
| Evaluated PHP source | `constant_expressions_classes`, `constant_expressions_dynamic`, `self_class_const_in_unknown_scope`, `self_in_eval`, `use_no_eval_conflict` |
| Opens the entry file or inspects its path or basename | `constants_002`, `constants_006`, `ns_053` |
| Requires zend_test, changes OPcache optimization or enables multibyte source handling, respectively | `const_deprecation`, `ns_026`, `ns_086` |
| Reflection during autoload of an incompletely linked class | `use_unlinked_class` |
| Constructor compatibility or compound assignment outside the topic | `constructor_abstract_grantparent`, `self_and`, `self_mod`, `self_or`, `self_xor` |

I read every selected program and checked its dependencies before freezing
the [manifest](php-8.4.29.sha256). Each file has only TEST, FILE and one
expectation (85 EXPECT and 60 EXPECTF). The programs use fixed inputs and
SDK built-ins, including SPL for ArrayObject, SplObserver and SplSubject.
The shutdown callbacks in `lsb_010` only print class-specific strings.
The self-reference in `ns_064` is traversed a fixed number of times.
No selected test needs external files, processes or network access.

The cases cover global fallback and shadowing for functions and constants,
aliases in default arguments, grouped imports, namespace declaration
rules and late static binding through callbacks and exception handlers.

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
scratch=$(mktemp -d /private/tmp/zend-names.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-names/php-8.4.29.sha256
report="${PRIVATE:?}/zend-names.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
817a00252e3fcef9857113123411e3a9b0fb5042c2ba446960725632e7d4d1c8  $manifest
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
test "$#" -eq 145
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
