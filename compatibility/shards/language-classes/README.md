# Language operators, classes and inheritance on PHP 8.4.29

**112 of 149 tests passed all three comparisons.** Stock PHP met all 149
expectations and `phpc run` matched stock every time. The relocatable VM
and linked embedded executable each matched 112 cases, differed on one
filename length and could not run 36 cases. The [manifest](php-8.4.29.sha256)
retains all 149 paths.
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

| Area | Strict pass, exit 0 | Strict pass, exit 255 | Expectation only | Pack and link failed |
| --- | ---: | ---: | ---: | ---: |
| Operators | 36 | 0 | 0 | 0 |
| Classes and inheritance | 53 | 23 | 1 | 36 |
| Total | 89 | 23 | 1 | 36 |

Strict passes match stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). These include 23
expected errors. For example, instantiating an abstract class and calling
a private parent constructor both produced the expected fatal errors.
The driver exited 1 with 112 PASS, 37 FAIL and no skips, unsupported
cases, timeouts or signals. This measures observable behavior on the
selected inputs only. It does not establish native execution.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`187710426480589fd0bd4a8fd391920052c48059` and the compiler built from
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Stock, run and VM used the
PHP 8.4.29 NTS CLI from `phpc-8.4.29-darwin-aarch64-v2`. Embedded used
the same SDK with its full registry. The manifest, compiler and archive
hashes below matched before and after the run. The report matched the
full SDK fingerprint and all 149 pins.

### Filename length

In `tests/classes/constants_basic_001.phpt`, a class constant holds
`__FILE__`. The first stdout difference in each virtual target was at
byte offset 269. Stock and run printed `string(95)` for the staged filename.
Both virtual targets printed `string(33)`, the byte length of
`/__phpc__/constants_basic_001.php`. The physical length depends on the
temporary directory. The driver translates the displayed root but leaves
the printed count intact, as in the [path investigation](../path-identity/README.md).

All modes exited 255 with matching stderr. Both virtual transcripts
satisfied `EXPECTF`, which accepts variable lengths. The verdict remains
`EXPECTATION_MATCH`, a strict failure classified as `expectation_only`.

### Compile rejections

In each of the other 36 failures, packing exited 255 without a bundle
and matched stock exit status and both output streams (`pack_diagnostic=MATCH`).
Embedded linking also exited 255. Neither target executed. The driver
requires every other mode to pass for `EXPECTED_REJECTION`, so all 36
remain `FAIL` and count as `harness_error` under the
[census rules](../../census/README.md#read-the-counts).

These are all 36 rejected paths under `tests/classes/`. Append each
suffix to its prefix and add `.phpt`.

| Prefix | Suffixes |
| --- | --- |
| `abstract_` | `derived`, `final`, `not_declared`, `redeclare` |
| `class_` | `final` |
| `clone_` | `005` |
| `constants_error_` | `001`, `005`, `006`, `007` |
| `constants_visibility_` | `005`, `006`, `error_003`, `error_004` |
| `final_` | `abstract`, `ctor1`, `private_ctor`, `redeclare` |
| `inheritance_` | `003`, `004` |
| `interface_` | `and_extends`, `constant_inheritance_006`, `constant_inheritance_007`, `member`, `method`, `method_final`, `method_private` |
| `method_override_optional_arg_` | `001`, `002` |
| `visibility_` | `000a`, `000b`, `001a`, `001b`, `002a`, `002b`, `003b` |

## Selection and review

The selection rule was fixed before execution. Start with regular PHPTs
directly in `tests/lang/operators/` and `tests/classes/` at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Take all
operator names. For classes, take only filenames beginning with
`abstract`, `class_`, `clone_`, `constants_`, `ctor_`, `destructor_`,
`final`, `inheritance`, `interface`, `method_override`, `visibility_`,
`assign_op_` or `incdec_`.

Remove paths in the six original manifests listed below. Bound manual
review to complete files of at most 2,048 bytes including expectations.
Keep self-contained, deterministic cases supported by the driver on
64-bit PHP, including expected errors. Defer cases needing external
fixtures, unbounded resources or host-dependent input. Sort by path and
freeze the pins before measuring. Do not replace failures.

| Directory | Matched names | Already claimed | Over size limit | Reviewed | Deferred after review | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `tests/classes/` | 119 | 1 | 2 | 116 | 3 | 113 |
| `tests/lang/operators/` | 64 | 0 | 22 | 42 | 6 | 36 |
| Total | 183 | 1 | 24 | 158 | 9 | 149 |

Of the 283 class tests, 164 were outside the prefixes. Only
`clone_001.phpt` overlapped [upstream](../../upstream/php-8.4.29.sha256).
No matched name belonged to [stdlib](../../stdlib/upstream.sha256),
[Zend calls](../zend-calls/php-8.4.29.sha256),
[standard arrays](../standard-array/php-8.4.29.sha256),
[standard strings](../standard-strings/php-8.4.29.sha256) or
[Zend objects](../zend-objects/php-8.4.29.sha256).

I reviewed every section of all 158 candidates and both included files
before execution. These nine cases were deferred.

- `constants_basic_003` and `interface_optional_arg_003` include separate
  `.inc` files defining a class and an interface respectively. Neither
  dependency is covered by the PHPT digest.
- `constants_comments_001` requests `opcache.save_comments=1`. The
  [driver](../../phpt.py) rejects this setting for the embedded runtime.
- The six `operator_*_variation.phpt` files with stems `equals`,
  `gt_or_equal`, `identical`, `lt_or_equal`, `notequals` and `notidentical`
  require four-byte integers in `SKIPIF`. The `gt` and `lt` variations
  also exercise 32-bit boundaries but have no such restriction.

All 149 [pins](php-8.4.29.sha256) cover complete files with `TEST` and
`FILE`. There are 76 literal `EXPECT` and 73 formatted `EXPECTF` sections.
The 14 remaining `SKIPIF` sections only check for eight-byte integers.
Only `clone_006` sets `INI` (`error_reporting=2047`). The two `eval` calls
in `abstract_static` and `constants_basic_006` use fixed class declarations.
The programs need no external fixtures, filesystem I/O, network, child
processes or cleanup. `constants_basic_001` dumps the value of `__FILE__`
without opening the file.

## Reproduce offline

Use Bash from the repository root on macOS with Python 3.9+, Git with
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](https://nwidart.github.io/phpc/guides/executable/)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before exporting its revision.
Review all sections and dependencies again before changing any pins.

The commands verify the [release inventory](../../census/README.md#verify-the-inventory),
the six prior selections and the local files. The sandbox denies networking
to the driver and its children. The raw report stays private.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/language-classes.XXXXXXXX)
export TMPDIR="$scratch"
manifest="$PWD/compatibility/shards/language-classes/php-8.4.29.sha256"
report="${PRIVATE:?}/language-classes.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
53171ebc0579b97707785a539ae1dcff95dea809af7e6c5281db57252c58b04f  $manifest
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
claimed = {p for name, paths in registered.items() if name != "language-classes" for p in paths}
for line in Path(sys.argv[2]).read_text().splitlines():
    digest, path = line.split("  ")
    if path in claimed or pins.get(path) != digest:
        sys.exit(f"Duplicate or changed pin: {path}")
    claimed.add(path)
PY
(cd "$PHP_SRC" && shasum -a 256 -c "$manifest")

# All verified paths are simple relative names.
set -- $(awk '{print $2}' "$manifest")
test "$#" -eq 149
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
test "$rc" -le 1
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
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print(Counter((r.get("stock_exit"), classify(r)) for r in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"], row.get("pack_diagnostic"))
PY
~~~

Exit 1 retains failures in the report. Exit 2 indicates a selection,
argument or preflight error. Check skips and unsupported counts even on exit 0.
