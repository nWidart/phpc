# JSON and filtering on PHP 8.4.29

**149 of 150 tests matched stock PHP in all three modes.** All 84 filter
cases and 65 of 66 JSON cases passed. The [manifest](php-8.4.29.sha256)
pins the complete PHPT files at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 matched
the tagged blob, the [release inventory](../../census/README.md#verify-the-inventory)
and the checkout.

## Frozen SDK result

Stock PHP 8.4.29 NTS met all 150 expectations and exited 0 each time.
All three modes executed every case. The [driver](../../phpt.py) compared
exit status, stdout and stderr under its [path rules](../../README.md#reading-results).

| Mode | Strict matches | Failures |
| --- | ---: | ---: |
| `phpc run` | 150 | 0 |
| Relocatable VM | 149 | 1 |
| Linked embedded | 149 | 1 |

The single failing test was `ext/json/tests/json_encode_exceptions.phpt`.
It dumps a caught `JsonException`. In both VM and embedded output, the first
difference was at stdout byte offset 242. The exception's file field
reported `string(36)` for the virtual filename. Stock reported `string(94)`
for the physical filename in this run. The driver translates the virtual
root in the filename but leaves the printed length intact. The physical
length can vary with the temporary directory.

Both outputs satisfied `EXPECTF`, which accepts variable lengths and paths.
Exit status and stderr matched. This counts as one strict `FAIL` with
verdict `EXPECTATION_MATCH`. The driver exited 1. There were no skips,
unsupported cases, timeouts or pack rejections.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`119220217ddfbcbe7d8a23659d188b66b1f76120`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The compiler and archive hashes
below matched before and after the run. The SDK fingerprint including
stock PHP matched the [frozen census](../../census/README.md#php-8429-frozen-result).
These results cover this sample and build only. They do not establish native
dispatch. Registration and Linux verification are separate work.

## Selection and review

I fixed the rule and staged the manifest before running the driver. Start
with every PHPT under `ext/filter/tests/` and `ext/json/tests/` in release
inventory order. Apply each exclusion to the remaining paths only.

| Step | Filter | JSON |
| --- | ---: | ---: |
| In the inventory | 122 | 97 |
| Exclude paths in the [twelve registered selections](../../census/README.md#twelve-report-snapshot) | 1 | 9 |
| Exclude `GET`, `POST`, `COOKIE`, `ENV` or `XFAIL` sections | 17 | 0 |
| Defer conditional setup or cleanup (`SKIPIF` or `CLEAN`) | 8 | 7 |
| Defer remaining filenames containing `oom` | 0 | 6 |
| Defer INI sections other than `precision=14` or `serialize_precision=-1` | 4 | 0 |
| Defer whole files over 3,072 bytes to bound manual review | 6 | 4 |
| Reviewed manually | 86 | 71 |
| Defer after review | 2 | 5 |
| Pinned | 84 | 66 |

The [upstream selection](../../upstream/php-8.4.29.sha256) already has
`callback_closure` in filter and `json_validate_003`, `json_encode_basic_utf8`
and `json_encode_recursion_01` in JSON. [Stdlib](../../stdlib/upstream.sha256)
shares the last two and adds `json_decode_exceptions`, `json_decode_invalid_utf8`,
`json_encode_pretty_print`, `json_encode_unescaped_slashes`,
`json_exceptions_error_clearing` and `json_validate_001`. The other ten
selections have no paths here. Names omit `.phpt`.

The CLI driver does not simulate HTTP requests. I also excluded tests
that supply their own environment. The
[census](../../census/evidence.py) requires self-contained tests without
XFAIL or extra fixture hashes. I excluded all conditional and cleanup
sections to avoid host-specific skips, stack and memory stress tests and
cleanup scripts. The four remaining INI exclusions need
`default_charset`, `opcache.enable_cli=0` or `filter.default`, outside
the shared VM and embedded profile.

I read all sections of the 157 candidates and checked their dependencies.
I left seven out before measurement.

| Directory | Tests | Reason |
| --- | --- | --- |
| Filter | `bug44779` | Dumps the launcher-dependent `PHP_SELF` value and its length. |
| Filter | `bug52929` | Uses an 8,000-byte input to probe a regex stack exhaustion regression. |
| JSON | `bug62369` | Builds 550 nested arrays to exercise deep encoder recursion. |
| JSON | `json_encode_basic`, `unsupported_type_error` | Open the source file as a resource. The driver removes the entry before VM and embedded execution. |
| JSON | `json_validate_002`, `json_validate_004` | Require `json_validate_requires.inc`. I checked the tagged helper, which catches validation errors and prints their details. Its bytes fall outside the whole-PHPT pins. |

Each pin has one `TEST`, one `FILE` and one expectation (132 `EXPECT`,
18 `EXPECTF`). All 84 filter tests declare only `filter` in `EXTENSIONS`.
Six set `precision=14`. Five JSON tests set `serialize_precision=-1`.
There are no other sections.

The filter tests validate literal URLs, addresses, numbers and booleans,
exercise sanitizers and callbacks, and check errors and missing CLI inputs.
They perform no DNS lookups. The JSON cases cover decoding, validation, Unicode,
serialization hooks, cyclic references, partial output and exception handling.
`bug73254` opens an empty `php://temp` stream without writing to it.
`json_encode_invalid_key_aborts` evaluates a fixed class declaration with
an invalid UTF-8 property name. The selected programs need no external
files, network access or child processes.

## Reproduce offline

Use Bash at the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute paths
for a trusted, stable php-src checkout (`PHP_SRC`), the verified compiler
(`PHPC`), its matching full SDK (`PHPC_EMBED_RUNTIME`) and a private
directory outside this repository (`PRIVATE`). Confirm the build revision
before exporting it. Review any changed inputs before executing them.

The preflight verifies the release inventory, registered claims, checkout
and frozen hashes. The sandbox denies networking for the driver and its
children. Keep the report private. Its contents include local paths.

~~~bash
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/json-filter.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/json-filter/php-8.4.29.sha256
report="${PRIVATE:?}/json-filter.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
24be01c8b4626d4e2da35a43a8d4072cceddf65178f7c0ba5253382f14270775  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import hashlib, sys
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, reviewed
from inventory import inventory

root = Path(sys.argv[1]).resolve()
pins = inventory(root, "8.4.29")
seen = set()
for selection in SELECTIONS:
    if selection != "json-filter":
        seen.update(reviewed(selection, "8.4.29", pins))
for line in Path(sys.argv[2]).read_text().splitlines():
    digest, name = line.split("  ")
    path = root / name
    if (name in seen or pins.get(name) != digest or path.resolve() != path
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
        sys.exit(f"Invalid or overlapping pin: {name}")
    seen.add(name)
PY

# The frozen paths contain no spaces or shell patterns.
set -- $(cut -c 67- "$manifest")
test "$#" -eq 150
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$manifest" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import classify, decode
from compare import validate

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
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 means a failure or no passes. Exit 2 indicates a selection,
argument or preflight error.
