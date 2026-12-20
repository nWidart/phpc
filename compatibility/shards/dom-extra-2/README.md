# PHP 8.4.29 DOM extra cases, second batch

**158 of 160 tests matched stock in all three modes.** Stock PHP met the
upstream expectations of the 159 tests it ran. `phpc run` matched every
executed stock result. The relocatable VM and linked embedded program each
matched stock exit status, stdout and stderr for 158 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure, which matched its
expectations in both targets. One test was skipped by its SKIPIF. No cases
were unsupported by the driver or timed out, and there were no pack
diagnostics or expected rejections.

| Stock exit | Selected | Strict passes | Expectation only | Skipped |
| --- | ---: | ---: | ---: | ---: |
| 0 | 158 | 157 | 1 | 0 |
| 255 | 1 | 1 | 0 | 0 |
| Not run | 1 | 0 | 0 | 1 |

## Diagnostics

`ext/dom/tests/dom_set_attr_node.phpt` ran in both targets and satisfied
its `EXPECTF`, but its transcript differed from stock. The test dumps a
`DOMException`, whose protected `file` property holds the script path.
Stock printed `string(88)`. Both targets printed `string(31)` for the same
rewritten text. The driver rewrites candidate paths to the stock path
before comparing, so this is consistent with the shorter runtime path in
the relocated targets, as in the
[Zend bug regressions](../zend-bugs-high-2/README.md#diagnostics) and the
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308).

`ext/dom/tests/gh17145.phpt` skipped with `skip Upstream libxml bug causes
incorrect output, fixed in GNOME/libxml2@b8597f4`. Its SKIPIF requires
`LIBXML_VERSION` 21300 or later, which the SDK's libxml2 does not meet.

`ext/dom/tests/DOMDocument_item_cache_invalidation.phpt` exited 255 in
all four executions. Its last section removes list items while indexing
past the end and raises the expected uncaught `Error` for a call to
`getAttribute()` on null.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `729daa542879ac3830e73330516a60e8e9bbd1a0`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job and a 30-second timeout, from 03:05 to 03:10 UTC on a
shared host with a load average near 3. No automatic extensions were
enabled and the sandbox denied network access.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 451 `dom-extra` candidates that remained after the
[first batch](../dom-extra/README.md). Its expanded `--list` output has
SHA-256 `66b02c42aae358d43adb08307f9e6ef49d1db9e004a6f96ec67251db913e8e83`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I regenerated the list and the summary at `729daa5`
and both matched byte for byte. The pool has 135 ready, 285 review and 31
blocked paths. None of its paths appears in another manifest.

I reviewed the pool in inventory order and stopped at the 160th selected
test, `modern/spec/dom_parsing_gh47.phpt`. This covered the first 385
paths. The remaining 66, from `modern/spec/dom_parsing_gh47_bis.phpt`
onward, were not reviewed. I deferred 225 of the reviewed paths before
execution. The table lists stems under `ext/dom/tests/`.

| Reason | Count | Files |
| --- | ---: | --- |
| Candidate tier `blocked`: `ENV` sections, OPcache memory protection, `zend_test` | 30 | `DOMDocument_load*` and `DOMDocument_loadXML*` `_basic`, `_error*` and `_variation*` (26), `DOMXPath_reconstruct_callbacks_gc`, `DOMXPath_reconstruct_callbacks_ns_gc`, `gh17201`, `libxml_global_state_entity_loader_bypass` |
| First-batch deferral kept: files, stream wrappers, DTD and XInclude options, large generated inputs | 21 | `DOMDocument_loadHTMLfile_error2`, `DOMDocument_load_error6`, `DOMDocument_saveHTMLFile_error2`, `DOMDocument_saveHTMLFile_invalid_filename`, `bug74004`, `gh17223`, `modern/html/encoding/HTMLDocument_encoding_edge_case_01` through `07`, `modern/html/encoding/gh17481`, `modern/html/interactions/HTMLDocument_saveHTMLFile_empty_path`, `modern/html/parser/HTMLDocument_fromFile_empty_path`, `modern/html/parser/HTMLDocument_fromFile_nul_terminator_cases_path`, `modern/html/parser/HTMLDocument_fromFile_with_failing_stream_wrapper`, `modern/html/parser/HTMLDocument_fromFile_with_working_stream_wrapper`, `modern/html/parser/HTMLDocument_parse_options`, `modern/html/serializer/HTMLDocument_serialize_failing_stream` |
| Requires or includes another file (`dom_test.inc`, `test_utils.inc`, `gh12870.inc`, `server.inc`) | 72 | `DOM4_*` (17), `modern/css_selectors/*` (27), `modern/spec/Document_create*`, `Element_setAttribute*`, `*_getElementsByTagName*` (10), `DOMDocument_encoding_basic`, `DOMDocument_validate_on_parse_basic`, `DOMDocument_validate_on_parse_variation`, `DOMElement_hasAttributes_basic`, `DOMNode_issamenode_basic`, `dom001`, `dom_namespacenode_clone_xinclude`, `domattributes`, `domchardata`, `domelement`, `domxpath`, `gh12870_a`, `gh12870_b`, `gh14702`, `ghsa-p3x9-6h7p-cgfc_001` through `003`, `modern/html/encoding/HTMLDocument_createFromFile_http_header` |
| Reads, writes or deletes fixture files, or uses `CLEAN` | 89 | `DOMDocument_schemaValidate*` (14), `DOMDocument_loadHTMLfile*` (4), `DOMDocument_saveHTMLFile*` and `DOMDocument_saveHTML_basic_gte_2_13` (5), `DOMDocument_relaxNGValidate_*` (3), `DOMNode_insertBefore_error2` through `6`, `modern/html/encoding/*` fixtures (11), `modern/html/parser/*` fixtures (14), `modern/html/serializer/HTMLDocument_serialize_ns_imported_02` through `06`, and 28 others such as `dom003` through `dom006`, `bug80268`, `gh17224` and `modern/spec/Node_baseURI` |
| Calls `xinclude()` | 6 | `DOMDocument_getElementsByTagName_liveness_xinclude`, `DOMNode_isEqualNode`, `bug43364`, `dom_xinclude`, `dom_xinclude_errors`, `gh17847` |
| SKIPIF reads the environment (`SKIP_ASAN`) | 3 | `DOMDocument_saveXML_XML_SAVE_NO_DECL`, `gh23116`, `gh23120` |
| `LIBXML_NOENT` with an external DocBook DTD URL | 2 | `DOMDocument_adoptNode`, `bug54601` |
| SKIPIF requires a debug build | 2 | `modern/common/template_indirect_removal`, `modern/common/template_simplexml` |

The file, include, XInclude and environment groups come from a screen
for `require`, `include`, `xinclude()`, `__DIR__`, `CLEAN`, file loading
and saving, `createFromFile`, `file_get_contents`, `file_put_contents`,
`fopen`, `unlink`, stream wrappers and `getenv`. I checked each include
match by hand and kept three false positives in review, where `include` is
only an element name or XPath function name. I read every other reviewed
path in full, including SKIPIF and INI. The first batch's keyword-only
deferrals `bug73907`, `bug74416` and `delayed_freeing/attribute_declaration`
were read again and selected.

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (137 EXPECT and 23 EXPECTF). Twelve also have CREDITS. 159
need `dom`; `gh22077` has no EXTENSIONS section and only uses `dom`.
`modern/html/parser/user_error_handler` sets `error_reporting=0`, which the
embedded runtime profile accepts.

Thirteen have SKIPIF sections that only inspect constants, classes or
methods: `class_exists('DOMXPath')` for `DOMXPath_clone`,
`DOMXPath_constructor_registered_functions` and `DOMXPath_quote`; libxml2
version checks for `bug38474`, `bug76285` and `gh17145`; a 64-bit check
for `gh15654` and five `modern/spec/CharacterData_*` tests; and
`method_exists()` for `gh22219`.

The programs use fixed inline XML and HTML strings and SDK built-ins,
including Reflection, `serialize()` and `unserialize()`, XPath callbacks,
RelaxNG and XML Schema validation from inline sources, and C14N.
`DOMXPath_callables`, `DOMXPath_callables_errors`, `gh12002` and
`modern/html/parser/Element_innerHTML` call `mt_rand(1, 1)` or
`random_int(1, 1)` only to defeat constant folding. Selected doctypes and
entities name external DTDs, notations and unparsed entities, but no
selected test enables DTD loading, entity substitution with external
entities or XInclude, so libxml2 fetches nothing. `compareDocumentPosition/entity`
and `delayed_freeing/element_declaration` pass `LIBXML_NOENT` with
internal declarations only. No selected test opens files, starts
processes or uses the network.

The cases cover node insertion and hierarchy checks, `compareDocumentPosition`,
delayed freeing after removal, namespace reconciliation on import and
clone, `getElementById` bookkeeping, attribute and entity reference
lifetimes, XPath callbacks and reconstruction, HTML5 parsing and
serialization, modern `Dom\XMLDocument` cloning and import, and
`CharacterData` offset edge cases.

I verified each whole-file SHA-256 against the php-8.4.29 tag
(`7d70f887545452179c543abf44c97d643498f62d`), the checkout and the
[release inventory](../../census/README.md#verify-the-inventory).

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
scratch=$(mktemp -d /private/tmp/dom-extra-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/dom-extra-2/php-8.4.29.sha256
report="${PRIVATE:?}/dom-extra-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
250602eac936f6215592c566671424e03e63bd53756bc6f972cdf92a2422c31e  $manifest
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
test "$#" -eq 160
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
