# Zend calls and arguments on PHP 8.4.29

The [manifest](php-8.4.29.sha256) claims 100 new paths from php-src
`php-8.4.29` at `7d70f887545452179c543abf44c97d643498f62d`. Each SHA-256
covers the complete PHPT. All pins matched the [release inventory](../../census/README.md)
and the working files. The manifest has no overlap with the
[upstream](../../upstream/php-8.4.29.sha256) or
[stdlib](../../stdlib/upstream.sha256) selections.

## Review boundary

The following patterns apply immediately under `Zend/tests/` at that tag.

| PHPT pattern | Claimed | Focus |
| --- | ---: | --- |
| `named_params/*.phpt` | 30 | Defaults, attributes, forwarding, duplicate and missing parameters |
| `arg_unpack/*.phpt` | 12 | Arrays, generators, reference passing and argument order |
| `call_user_func*ref*.phpt` | 2 | References in indirect calls |
| `variadic/*ref*.phpt`, `variadic/closure_invoke.phpt` | 4 | Reference requirements and signature compatibility |
| `closure_0[0-4][0-9].phpt`, `closure_call*.phpt` | 52 | Capture, return by reference, invocation, scope and rebinding |

Of 106 candidates, six already belong to the upstream selection and remain
there with their original hashes. These are `arg_unpack/by_ref_separation.phpt`,
`arg_unpack/string_keys.phpt`, `arg_unpack/traversable_throwing_exception.phpt`,
`named_params/func_get_args.phpt`, `named_params/internal_variadics.phpt` and
`variadic/by_ref.phpt`. No stdlib paths matched. No new candidate was deferred.

Review covered every section of all 100 files before execution. Each has
`TEST`, `FILE` and either `EXPECT` (61) or `EXPECTF` (39). Only
`arg_unpack/gh25313.phpt` adds `CREDITS`. None needs external fixtures,
setup, cleanup, network access, subprocesses or filesystem writes.
The largest argument list unpacks two 10,000-element arrays.

## Frozen SDK result

**89 of 100 paths passed all three comparisons.** On 2026-12-19, the
[driver](../../phpt.py) at `99464c53e7664500a9b08a286bf28f6d06d4879c`
ran offline on macOS 27.2.1 arm64. The compiler was built from
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Its binary and the SDK archive
matched the hashes below before and after the run. The complete SDK
fingerprint matched the earlier upstream run with the full v2 registry.

Stock PHP 8.4.29 NTS from `phpc-8.4.29-darwin-aarch64-v2` satisfied every
PHPT expectation. Each comparison checks exit status, stdout and stderr
under the [driver's path rules](../../README.md#reading-results).

| Stock exit | Cases | Strict passes | Expectation only | Pack and link failed |
| --- | ---: | ---: | ---: | ---: |
| 0 | 80 | 76 | 4 | 0 |
| 255 | 20 | 13 | 1 | 6 |
| Total | 100 | 89 | 5 | 6 |

`phpc run` matched all 100. Relocatable VM and linked embedded each ran
94 cases and matched 89. VM and embedded recorded the same 11 failures.
The driver exited 1 with 89 PASS, 11 FAIL, zero SKIP and zero UNSUPPORTED.
There were no timeouts. This measures observable behavior on this build
only. It does not establish native dispatch or update the shared census.

### Five executed differences

Both targets matched stock exit and stderr and satisfied `EXPECTF` in
each case. The first stdout difference was a `var_dump` byte count.
The driver translates the virtual root in text. The printed length still
reflects the shorter virtual path. These remain strict failures with
verdict `EXPECTATION_MATCH`.

| Path relative to `Zend/tests/` | First differing length |
| --- | --- |
| `closure_020.phpt`, `closure_026.phpt` | Closure file path |
| `closure_034.phpt`, `closure_035.phpt` | Closure name containing its file path |
| `named_params/backtrace.phpt` | Stack frame file path |

### Six failures before target execution

VM packing matched the stock diagnostic in all six cases. Embedded linking
also exited 255. Neither target executed. The driver requires a VM-only
failure for `EXPECTED_REJECTION`, so all six retain verdict `FAIL` and
fall under `harness_error` using the [census rules](../../census/README.md#read-the-counts).

| Path relative to `Zend/tests/` | Rejected construct |
| --- | --- |
| `arg_unpack/positional_arg_after_unpack_error.phpt` | Positional argument after unpacking |
| `named_params/attributes_duplicate_named_param.phpt` | Repeated attribute argument name |
| `named_params/attributes_positional_after_named.phpt` | Positional attribute argument after a named one |
| `named_params/positional_after_named.phpt` | Positional argument after a named one |
| `named_params/unpack_and_named_2.phpt` | Unpacking after a named argument |
| `variadic/illegal_variadic_override_ref.phpt` | Override drops required by-reference passing |

## Reproduce offline

Use a trusted, stable checkout on macOS with `sandbox-exec`, Python 3.9+
and Git with `--no-lazy-fetch`. From the repository root, set `PHP_SRC` to
the local php-src checkout, `PHPC` to the absolute path of the frozen
compiler and `PHPC_EMBED_RUNTIME` to the matching
[embedded SDK installation](https://nwidart.github.io/phpc/guides/executable/). Verify the compiler
build record before setting its revision. Keep other builds separate.
Review every section again before changing a pin.

This example checks the exact reviewed manifest, the [census](../../census/README.md)
and the checkout bytes. The driver uses fresh work directories in private
scratch space. The sandbox denies network access to the driver and its children.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/zend-calls.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-calls/php-8.4.29.sha256
cat > "$scratch/inputs" <<EOF
ea421befb694dfbd413e2b54c6f639e53d446e9f295c44c22dae4fcf30ef8866  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")

# All pinned names are plain relative paths without spaces or shell patterns.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 100
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$scratch/zend-calls.json" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$scratch/pins" "$scratch/zend-calls.json" <<'PY'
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
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Keep raw JSON private. Exit 1 preserves failing comparisons in the report.
Exit 2 indicates a preflight or argument error. Inspect the summary even on
exit 0, which permits skips and unsupported cases.
