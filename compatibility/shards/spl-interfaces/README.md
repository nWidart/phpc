# SPL interfaces and regressions on PHP 8.4.29

**All 120 [pinned tests](php-8.4.29.sha256) matched stock PHP in all three
modes.** The SDK CLI met every upstream expectation. Each of `phpc run`,
relocatable VM and linked embedded execution matched its exit code, stdout
and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported tests, timeouts,
pack rejections or expectation-only matches.

## Diagnostics

Stock exited 0 for 110 tests. These include undefined variable and offset
warnings in `array_026`, undefined key warnings in `bug70852`, a dynamic
property deprecation in `bug61326` and an indirect modification notice in
`bug64106`. All ten nonzero exits below occurred during execution.
Names omit `.phpt`.

| Stock exit | Cause | Tests |
| ---: | --- | --- |
| 1 | Explicit exit from a recursive iterator callback | `gh24264_1`, `gh24264_2`, `gh24264_4` |
| 255 | Iteration by reference with an overridden `current()` | `array_019` |
| 255 | Uninitialized recursive iterator | `bug41828`, `bug54281` |
| 255 | Missing class after autoload | `bug48023` |
| 255 | Undefined iterator method | `bug49972`, `gh16574` |
| 255 | Parse error inside an autoload callback | `bug74372` |

The offline run on 2026-12-19 used macOS 27.2.1 arm64, PHP 8.4.29 NTS,
the [driver](../../phpt.py) at `119220217ddfbcbe7d8a23659d188b66b1f76120`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The commands below give the
manifest, compiler and archive SHA-256 values verified before and after
execution. The report matched the expected SDK fingerprint and all 120
whole-file hashes. This evidence covers only this sample and build.
It does not establish native dispatch. Census registration and Linux
verification remain separate.

## Selection and exclusions

The [release inventory](../../census/README.md#verify-the-inventory)
contains 783 tests under `ext/spl/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). I excluded all paths in
the [twelve registered selections](../../census/evidence.py) at
`119220217ddfbcbe7d8a23659d188b66b1f76120`. Of the 158 distinct SPL
paths already claimed, 150 belong to [SPL collections](../spl-collections/README.md)
and eight to stdlib. Upstream shares two of the eight.

Of the remaining 625 paths, 409 matched the prefixes below. Lowercase the
path relative to `ext/spl/tests/` for prefix matching only. Keep the
original spelling and inventory order. Limit whole files to 800 bytes,
or 500 bytes for the larger group of numbered regressions.

| Prefixes | Unclaimed | Within size limit | Simple sections | Pinned |
| --- | ---: | ---: | ---: | ---: |
| `array`, `splarray`, `countable`, `class_` | 75 | 25 | 24 | 23 |
| `iterator`, `recursive`, `regexiterator`, `appenditerator`, `callbackfilteriterator`, `spl_iterator`, `spl_caching`, `spl_limit`, `spl_recursive` | 74 | 15 | 12 | 12 |
| `splobjectstorage/` | 29 | 22 | 19 | 14 |
| `bug`, `gh` | 231 | 124 | 116 | 71 |
| Total | 409 | 186 | 171 | 120 |

I read every section of these 186 files, including the skip and cleanup
programs, and checked their dependencies before freezing the manifest.
The simple format requires one `TEST`, one `FILE`, one `EXPECT` or
`EXPECTF`, and optionally one `CREDITS`. Names below omit `.phpt`.

The 15 files with extra sections stayed out of this run.

- `bug70868` and `gh14290` request unsupported PCRE settings.
  `gh14639` checks the allocator in `SKIPIF` and forces memory exhaustion.
  `gh16604_2` writes and deletes a file.
- Nine more override garbage collection or error reporting in `INI` —
  `SplObjectStorage/bug65967`, `SplObjectStorage/bug69108`,
  `SplObjectStorage/bug69227`, `array_006`, `bug63680`, `bug66127`,
  `recursive_tree_iterator_002`, `recursive_tree_iterator_004` and
  `recursive_tree_iterator_007`.
- `bug81587` declares SimpleXML. `bug55157_variation` has a `DESCRIPTION`
  section. Both fall outside the format rule.

I deferred another 51 files after inspecting their programs.

| Reason | Paths |
| --- | --- |
| File, directory or stream APIs, including path validation and temporary files | `bug36287`, `bug46051`, `bug47534`, `bug48361`, `bug54291`, `bug61828`, `bug62328`, `bug64023`, `bug65213`, `bug67359`, `bug70561`, `bug72888`, `bug77431`, `bug77751`, `bug81691`, `gh16477-2`, `gh16477`, `gh17463`, `gh20678`, `gh7809`, `gh9883-extra`, `gh9883` |
| Default autoloader can search the include path | `bug38325`, `bug52339`, `bug77359` |
| Extreme allocation sizes or a 200,000-iteration stress loop | `SplArray_fromArray`, `bug67247`, `bug71153` |
| Exact cycle or reference counts depend on runtime state | `SplObjectStorage/bug53071`, `gh8044` |
| Malformed or adversarial serialized records | `SplObjectStorage/SplObjectStorage_unserialize_invalid_parameter2`, `SplObjectStorage/bug70168`, `bug70068`, `bug70166` |
| Deletion during callbacks, reentrant mutation or memory lifetime probes | `SplObjectStorage/concurrent_deletion_addall`, `SplObjectStorage/concurrent_deletion_removeexcept`, `bug67538`, `bug67539`, `bug71204`, `bug71735`, `bug80663`, `gh16478`, `gh16479`, `gh16588`, `gh16589`, `gh16646`, `gh16646_2`, `gh18018`, `gh18322`, `gh20856`, `gh21499` |

The pins contain 100 `EXPECT`, 20 `EXPECTF` and 16 `CREDITS` sections.
Only `FILE` runs. The tests use SDK features such as Reflection and PCRE
with local classes, fixed data and in-memory serialization. Autoload
callbacks are defined inline. In `bug74372` the first callback evaluates
a fixed invalid expression to test parse error propagation. The cyclic
tree walk in `gh16054` breaks after 201 iterations. No pin needs external
fixtures, filesystem operations, network access or subprocesses.

## Reproduce offline

Use Bash from the repository root at this change, with Python 3.9+, Git
supporting `--no-lazy-fetch`, macOS `sandbox-exec` and a C toolchain. Set
absolute paths for a trusted, stable php-src checkout (`PHP_SRC`), the
verified compiler (`PHPC`), its matching [full SDK](../../../website/src/content/docs/guides/executable.md)
(`PHPC_EMBED_RUNTIME`) and a private directory outside the checkout
(`PRIVATE`). Verify the compiler build record before setting its revision.
Review all sections and dependencies again before changing a pin.

The first block verifies the tagged inventory, the twelve prior selections,
the manifest and checkout bytes. Use the same shell for both blocks.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/spl-interfaces.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/spl-interfaces/php-8.4.29.sha256
report="${PRIVATE:?}/spl-interfaces.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
3d251caa260ebdfb11d145a4eb094bc403e428af79430881d593fce12e1e420f  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "compatibility/census")
from evidence import reviewed
from inventory import inventory

pins = inventory(Path(sys.argv[1]), "8.4.29")
claimed = set()
for name in ("upstream", "stdlib", "zend-calls", "standard-array",
             "standard-strings", "zend-objects", "date-values", "language-classes",
             "reflection-symbols", "spl-collections", "standard-math", "bcmath-values"):
    claimed.update(reviewed(name, "8.4.29", pins))
seen = set()
for line in Path(sys.argv[2]).read_text().splitlines():
    digest, path = line.split("  ")
    if (path in claimed or path in seen or not path.startswith("ext/spl/tests/")
            or pins.get(path) != digest):
        sys.exit("Invalid or overlapping pin")
    seen.add(path)
if len(seen) != 120:
    sys.exit("Incomplete selection")
PY
cp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 120
~~~

Deny network access to the driver and its children. Keep the report private.
Check all outcomes even if the driver returns zero, which allows skips and
unsupported cases.

~~~sh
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
    if row.get("stock_exit") != 0 or row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~
