# Zend objects and properties on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 100 PHPTs from php-src
`php-8.4.29` at `7d70f887545452179c543abf44c97d643498f62d`.
Each SHA-256 covers the entire file. All 100 matched both the
[release inventory](../../census/README.md#verify-the-inventory) and the
checkout. Census registration awaits independent review.

## Review boundary

I read every section of 109 candidates before execution. The table gives
the complete candidate set under `Zend/tests/`. Append `.phpt` to each
name or pattern. Wildcards match within one directory.

| Directory | Names or patterns | Candidates | Pinned |
| --- | --- | ---: | ---: |
| Top level | `ctor_promotion_*` | 16 | 16 |
| `lazy_objects` | `get_properties`, `init_exception_leaves_object_lazy`, `init_may_leave_props_uninit`, `init_preserves_*`, `init_sets_prop_default_values`, `initializeLazyObject*`, `write_initializes` | 10 | 9 |
| `type_declarations` | `typed_properties_001` through `typed_properties_030` | 30 | 30 |
| `readonly_classes` | `readonly_class_dynamic_property`, `readonly_class_property*` | 4 | 3 |
| `readonly_props` | `array_append_initialization`, `by_ref_foreach`, `initialization_scope`, `magic_get_set`, `promotion*`, `readonly_clone_*`, `readonly_coercion_type_error`, `readonly_containing_object`, `readonly_modification`, `unset` | 20 | 19 |
| `property_hooks` | `abstract_hook`, `back*`, `field_*`, `get`, `get_*`, `property_promotion`, `set`, `set_*`, `virtual_read_write` | 29 | 23 |

Six paths already belong to [upstream](../../upstream/php-8.4.29.sha256).
They stay there with their original hashes. None of the candidates overlap
[stdlib](../../stdlib/upstream.sha256), [Zend calls](../zend-calls/php-8.4.29.sha256)
or [standard arrays](../standard-array/php-8.4.29.sha256).

- `lazy_objects/get_properties.phpt`
- `property_hooks/abstract_hook.phpt`, `property_hooks/backed_implicit_get.phpt`, `property_hooks/field_guard.phpt`
- `readonly_classes/readonly_class_property1.phpt`, `readonly_props/promotion.phpt`

Three more hook tests were deferred before execution.

- `backed_delegated_read_wirte.phpt` and `virtual_read_write.phpt` deliberately
  recurse to the stack limit. Both require `zend_test`, use `SKIPIF` and
  request `memory_limit=2G`.
- `set_value_parameter_type_variance_004.phpt` registers an autoloader and
  includes a separate `.inc` file outside the PHPT digest.

Each pinned file contains only `TEST`, `FILE` and either `EXPECT` (50) or
`EXPECTF` (50). None needs external fixtures, setup, cleanup, network access,
subprocesses or filesystem writes. The tests contrast promoted defaults
with uninitialized properties, successful lazy initialization with exceptions,
weak with strict assignments, and permitted clone resets with repeated writes.
Hook cases exercise backing storage, references and setter variance.

## Frozen SDK result

**74 of 100 passed all three comparisons.** Stock PHP met every PHPT
expectation and `phpc run` matched all 100. The relocatable VM and linked
executable each ran the same 74 cases. All 74 matched stock exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
There were **zero differences after execution**. The other 26 cases failed
before either target could run.

| Area | Strict passes with exit 0 | Strict passes with exit 255 | Pack and link failed |
| --- | ---: | ---: | ---: |
| Constructor promotion | 7 | 0 | 9 |
| Lazy initialization | 9 | 0 | 0 |
| Typed properties | 14 | 8 | 8 |
| Readonly classes and properties | 20 | 0 | 2 |
| Property hooks | 13 | 3 | 7 |
| Total | 63 | 11 | 26 |

The [driver](../../phpt.py) at `3a4be3c4a151fbfabc38a06d61c88de8f1217e1c`
ran offline on macOS 27.2.1 arm64 on 2026-12-19. Stock, run and VM used
the PHP 8.4.29 NTS CLI from `phpc-8.4.29-darwin-aarch64-v2`. Embedded used
the same SDK with its full registry. The SDK fingerprint matched the
[Zend calls run](../zend-calls/README.md). The compiler came from
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Its binary and the SDK archive
matched the hashes below before and after the run. This checks observable
behavior on this build only. It does not establish native execution.

### Compile rejections

For all 26 failures, VM packing exited 255 without a bundle and reproduced
both stock output streams exactly (`pack_diagnostic=MATCH`). Embedded
linking also exited 255. The driver requires all other modes to pass for
`EXPECTED_REJECTION`, so these remain `FAIL` and count as `harness_error`
under the [census rules](../../census/README.md#read-the-counts). The
driver exited 1 with 74 PASS, 26 FAIL, no skips, unsupported cases or
timeouts.

These are the rejected file names under `Zend/tests/`, grouped by prefix.
Append each suffix and then `.phpt`.

| Path prefix | Suffixes |
| --- | --- |
| `ctor_promotion_` | `abstract`, `additional_modifiers`, `callable_type`, `free_function`, `interface`, `not_a_ctor`, `null_default`, `repeated_prop`, `variadic` |
| `type_declarations/typed_properties_` | `006`, `007`, `008`, `013`, `014`, `015`, `017`, `025` |
| `readonly_classes/` | `readonly_class_property3` |
| `readonly_props/` | `promotion_error1` |
| `property_hooks/` | `backed_invariant`, `get_by_ref_backed`, `set_by_ref`, `set_variadic` |
| `property_hooks/set_value_parameter_type_variance_` | `001`, `002`, `005` |

For example, the setter variance cases `003` and `007` reached both targets
and reproduced stock exit 255 and its diagnostic. Cases `001`, `002` and
`005` produced matching pack diagnostics without reaching either target.

## Reproduce offline

Use a trusted, stable checkout on macOS with `sandbox-exec`, Python 3.9+
and Git with `--no-lazy-fetch`. From the repository root, set `PHP_SRC` to
the local php-src checkout, `PHPC` to the frozen compiler and
`PHPC_EMBED_RUNTIME` to the matching [SDK installation](https://nwidart.github.io/phpc/guides/executable/).
Use absolute paths and verify the compiler build record before exporting
its revision. Review every section again before changing any pin.

The example checks the four registered manifests and the selected files
before running only the reviewed paths. The sandbox denies networking for
the driver and its children. Keep the raw report in private scratch space.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/zend-objects.XXXXXXXX)
export TMPDIR="$scratch"
manifest="$PWD"/compatibility/shards/zend-objects/php-8.4.29.sha256
cat > "$scratch/inputs" <<EOF
17c6533344b78507b27918c89a206dcc558198e8e47a7102963d946a0858d5a3  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, inventory, reviewed_manifests

pins = inventory(Path(sys.argv[1]), "8.4.29")
registered = reviewed_manifests("8.4.29", pins, SELECTIONS)
claimed = {p for name, paths in registered.items() if name != "zend-objects" for p in paths}
for line in Path(sys.argv[2]).read_text().splitlines():
    digest, path = line.split("  ")
    if path in claimed or pins.get(path) != digest:
        sys.exit(f"Duplicate or changed pin: {path}")
    claimed.add(path)
PY
(cd "$PHP_SRC" && shasum -a 256 -c "$manifest")

# The reviewed paths contain no spaces or shell patterns.
set -- $(awk '{print $2}' "$manifest")
test "$#" -eq 100
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$scratch/zend-objects.json" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
test "$rc" -le 1
python3 -B - "$manifest" "$scratch/zend-objects.json" <<'PY'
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
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print(Counter((r.get("stock_exit"), classify(r)) for r in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"], row.get("pack_diagnostic"))
PY
~~~

Exit 1 retains failures in the report. Exit 2 indicates a selection,
argument or preflight error. Check skips and unsupported counts even on exit 0.
