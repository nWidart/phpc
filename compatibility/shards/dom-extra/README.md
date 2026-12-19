# PHP 8.4.29 DOM extra cases

**All 160 [pinned tests](php-8.4.29.sha256) passed in all three modes.**
Stock PHP met every upstream expectation. For each case, `phpc run`, the
relocatable VM and linked embedded execution matched stock on exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The offline driver exited 0. There were no failures, skips, unsupported
cases, timeouts, pack diagnostics, rejections or expectation-only matches.

Stock exited 0 for 157 cases and 255 for three. All four executions of
each of those three raised the expected uncaught error:

| Test | Uncaught error |
| --- | --- |
| `ext/dom/tests/gh17991.phpt` | `TypeError` assigning an object to `DOMAttr::$value` through a typed reference |
| `ext/dom/tests/modern/xml/XMLDocument_fromEmptyDocument_01.phpt` | `ValueError` for an invalid document encoding |
| `ext/dom/tests/modern/xml/XMLDocument_fromString_01.phpt` | `ValueError` for an empty source string |

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at repository revision
`7339e8f4ae7ac97a55ac6b713748094d94d7f099` ran on macOS 27.2.1 arm64
with compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. The full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS supplied stock PHP
and all three candidate modes. The run used one job, a 30-second timeout
and no automatic extensions. The commands below record the SHA-256 values
for the manifest, compiler, SDK archive and report's SDK metadata.

Every whole-file SHA-256 matched the tagged blob, frozen inventory, checkout
and report row. The manifest, checkout files, compiler and SDK archive
were unchanged after execution. These local results measure observable
behavior only. They do not establish native dispatch or detect memory leaks.
Independent review, registration and Linux verification remain separate.
The [published census](../../census/README.md#forty-one-report-snapshot)
is unchanged. The 20% target requires 4,344 strict matches out of 21,720.

## Selection and manual review

The candidate pool is the `dom-extra` scope of the
[candidate inventory](../../census/candidates/README.md#scopes). Its
`--list dom-extra` output at `53a1c40` matched the merged tool at
`8416401` byte for byte. It holds 611 paths under `ext/dom/tests/` at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`), each with a
whole-file SHA-256 that matched the
[release inventory](../../census/README.md#verify-the-inventory). None
overlap the registered selections or any other local shard manifest.
The static tiers only guided the screen below.

1. Defer the 31 `blocked` paths, which need an environment variable,
   `zend_test`, OPcache memory protection or an out-of-range memory limit.
2. Defer the 285 `review` paths, flagged for network, filesystem, include,
   process, random, clock or memory access, or for `SKIPIF`, `INI` or
   `CLEAN` sections.
3. All 295 `ready` paths contain only `TEST`, `EXTENSIONS`, `FILE`,
   `EXPECT`, `EXPECTF` and `CREDITS` sections. Read each whole file as
   Latin-1 and defer the 31 matching the expression below with Python
   `re.search` and `re.I`. It screens for fixture files, streams, file
   loading or saving, process and environment calls, time, randomness,
   memory inspection, INI access and large generated inputs. It
   deliberately over-excludes.
4. Sort the remaining 264 by byte length then path, both ascending, and
   take the first 160 (up to 812 bytes). I read the executable section and
   checked the dependencies of each of them. None needed deferral. I froze
   all 160 in inventory order before execution.

~~~text
include|require|__DIR__|__FILE__|\bfile_\w+|->(load|save)\s*\(|(load|save)(HTML|XML)?File|createFromFile|xinclude|schemaValidate\s*\(|relaxNGValidate\s*\(|tempnam|sys_get_temp_dir|\b(exec|system|shell_exec|passthru|proc_open|popen|unlink|fopen|readfile|chdir|getenv|putenv|sleep|usleep|microtime|hrtime|time|rand|mt_rand|random_\w+|uniqid|memory_get\w*|gc_\w+|ini_set|ini_get|register_shutdown_function|eval|libxml_set_external_entity_loader|libxml_set_streams_context)\s*\(|str_repeat|stream|php_ini|PHP_OS|PHP_INT_SIZE|LIBXML_(DOTTED_)?VERSION
~~~

The screen deferred these stems under `ext/dom/tests/`:

| Reason | Files |
| --- | --- |
| Loads, saves or streams through files or wrappers | `DOMDocument_loadHTMLfile_error2`, `DOMDocument_load_error6`, `DOMDocument_saveHTMLFile_error2`, `DOMDocument_saveHTMLFile_invalid_filename`, `bug74004`, `gh17223`, `modern/html/interactions/HTMLDocument_saveHTMLFile_empty_path`, `modern/html/parser/HTMLDocument_fromFile_empty_path`, `modern/html/parser/HTMLDocument_fromFile_nul_terminator_cases_path`, `modern/html/parser/HTMLDocument_fromFile_with_failing_stream_wrapper`, `modern/html/parser/HTMLDocument_fromFile_with_working_stream_wrapper`, `modern/html/parser/HTMLDocument_parse_options`, `modern/html/serializer/HTMLDocument_serialize_failing_stream`, `modern/xml/XMLDocument_createFromFile_empty_input`, `modern/xml/XMLDocument_fromFile_01` through `03`, `modern/xml/serialize_document_write_failure`, `modern/xml/serialize_document_write_mutation` |
| Passes DTD loading and XInclude parser options | `modern/xml/XMLDocument_fromString_03` |
| Builds large generated inputs | `modern/html/encoding/HTMLDocument_encoding_edge_case_01` through `07`, `modern/html/encoding/gh17481` |
| Keyword in a title, method name or DTD only | `bug73907`, `bug74416`, `delayed_freeing/attribute_declaration` |

The 160 selected files contain 143 `EXPECT` and 17 `EXPECTF` sections.
All need `dom`. One also needs `iconv` and another `simplexml`, both
built into the SDK. The programs use fixed inline XML and HTML strings.
Internal DTD subsets, notations and namespace URIs are never fetched, and
no selected test opens files, starts processes or uses the network.
`bug69373` reloads a small document 20 times. `gh16190` and
`delayed_freeing/without_contructor` use Reflection.

The cases cover legacy and modern node construction and reconstruction,
delayed freeing after removal, entity references with stale declarations,
`compareDocumentPosition`, `getElementById` bookkeeping, XPath results and
callbacks, HTML5 and XML serialization, canonicalization, namespace prefix
handling and many regression fixes for crashes and assertion failures.

## Reproduce offline

Run in Bash from the repository root on macOS with Python 3.9+, a C
toolchain and `sandbox-exec`. Set absolute paths for `PHP_SRC` (stable,
trusted php-src checkout), `PHPC` (verified compiler), `PHPC_EMBED_RUNTIME`
(matching full SDK) and `PRIVATE` (private directory outside the
repository). Verify compiler provenance before setting the revision.
Review all sections again before changing any pins. Keep raw reports private.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/dom-extra.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/dom-extra/php-8.4.29.sha256
report="${PRIVATE:?}/dom-extra.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
6dd987576fdb7cdc204cd0640a22ad3c52ca79652ae8fe3b8708c9b6ff267b8b  $manifest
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
