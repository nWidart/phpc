# Modern DOM on PHP 8.4.29

The [manifest](php-8.4.29.sha256) pins 145 distinct PHPTs under
`ext/dom/tests/modern/`. Every whole-file SHA-256 matched the checkout,
the Git blob at `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`)
and the [release inventory](../../census/README.md#verify-the-inventory).

## Frozen SDK result

**All 145 paths passed all three comparisons.** Stock PHP 8.4.29 NTS met
each expectation. It exited 0 in 141 cases and 255 in four. For every path,
`phpc run`, the relocatable VM and the linked embedded executable matched
stock exit status, stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

The four fatal errors occurred during execution. The other diagnostics
below came from tests that exited 0. Names omit `.phpt`.

| Cases | Expected diagnostic |
| --- | --- |
| `html/interactions/HTMLDocument_registerNodeClass_01` | Invalid base class for legacy DOM registration |
| `html/interactions/HTMLDocument_registerNodeClass_02` | Undefined method after rejected registration |
| `html/interactions/HTMLDocument_saveHTML_wrong_document` | Wrong document exception |
| `token_list/clone` | Attempt to clone an uncloneable token list |
| `html/interactions/HTMLDocument_clone` and `spec/Document_importNode_not_supported` | HTML parser warning and legacy import warning, respectively |
| `spec/NamedNodeMap_dimensions`, `spec/NodeList_dimensions` and `token_list/dimensions` | Four, four and three deprecations for converting offset 1.1 to an integer |

The remaining `EXPECTF` test, `extensions/Element_substitutedNodeValue`,
accepts two serializations of an empty root. All modes matched the exact
stock serialization.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `119220217ddfbcbe7d8a23659d188b66b1f76120`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The SDK fingerprint matched
the [frozen census](../../census/README.md#reproduce-the-frozen-import).
The manifest, compiler and archive hashes below matched before and after
the run. This measures observable behavior for these paths on this build.
It does not establish native dispatch. Census registration and Linux
verification remain separate follow-ups after independent review.

## Selection and review

I froze the selection before execution. Of 365 tracked PHPTs in this tree,
194 matched the directory and filename rules below. Use only direct children
of each listed directory. For `spec/`, the uppercase initial selects tests
named for DOM interfaces. Keep the original spelling and inventory order.
Exclude paths in all [twelve registered selections](../../census/README.md#twelve-report-snapshot).
None overlapped.

| Directory | Filename | Candidates | Contain `__DIR__` | Reviewed | Deferred after review | Pinned |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `common/` | All | 18 | 1 | 17 | 2 | 15 |
| `css_selectors/` | All | 37 | 27 | 10 | 0 | 10 |
| `extensions/` | All | 8 | 0 | 8 | 0 | 8 |
| `html/interactions/` | All | 21 | 1 | 20 | 1 | 19 |
| `spec/` | Starts with ASCII A–Z | 80 | 11 | 69 | 5 | 64 |
| `token_list/` | All | 30 | 0 | 30 | 1 | 29 |
| Total | | 194 | 40 | 154 | 9 | 145 |

First defer every file containing `__DIR__`. The 27 selector tests need
`test_utils.inc` and ten spec tests need PHP helpers for creating or dumping
nodes. The PHPT pins do not cover those dependencies. Two more tests read
HTML files (`spec/Node_baseURI` and `html/interactions/HTMLDocument_documentURI`).
`common/namespace_sxe_interaction` writes, reads and deletes XML files.
Names here omit `.phpt`.

I read every section and checked dependencies for the remaining 154 files.
I deferred the following nine before measuring.

- Both `common/template_indirect_removal` and `common/template_simplexml`
  require a debug build for `debugGetTemplateCount()`.
- Five `spec/CharacterData_` tests have integer-width guards in `SKIPIF`.
  These are the `insertData` and `substringData` edge cases and the three
  names ending in `_mod32`. Together with the debug tests, these account
  for every remaining `SKIPIF`.
- `html/interactions/HTMLDocument_saveHTMLFile_empty_path` calls the file
  writer even though it expects an empty-path error.
- `token_list/dimensions_error` opens `php://output` and includes the
  process's resource ID in the expected warnings.

Each pin has `TEST`, `EXTENSIONS` declaring only `dom`, and `FILE`.
There are 135 literal `EXPECT`, ten `EXPECTF` and five `CREDITS` sections.
No other sections remain. The tests use in-memory HTML and XML, including
XPath, live collections, template contents, class tokens and CSS selectors.
The two uses of `LIBXML_DTDATTR` read inline declarations. Entity definitions
are local literals. Namespace URIs and document type identifiers are data
and require no external resolution. Inputs are bounded, including 65,536
newlines for line tracking and a 6,144-byte selector argument. No pin needs
external fixtures, file access, network access, subprocesses or cleanup.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](https://nwidart.github.io/phpc/guides/executable/)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this as a Bash script. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/dom-modern.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/dom-modern/php-8.4.29.sha256
report="${PRIVATE:?}/dom-modern.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
5c36d454f2981923127a746df8d66dba0d10fca8c6e896d5c6177d039c51dbcb  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29.sha256 \
  compatibility/shards/{date-values,language-classes,reflection-symbols}/php-8.4.29.sha256 \
  compatibility/shards/{spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 145
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
if [ "$rc" -eq 2 ]; then exit "$rc"; fi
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
    if row["status"] != "PASS" or row.get("stock_exit") != 0:
        print(name, row.get("stock_exit"), row["verdict"])
PY
exit "$rc"
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
