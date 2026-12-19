# PHP 8.4.29 XML extension tests

**134 of 138 tests matched stock in all three modes.** Stock PHP met 135
expectations and skipped three cases. `phpc run` matched all 135. The
relocatable VM and linked embedded program each matched 134 under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure. No cases were unsupported or
timed out. `pack_diagnostics` recorded no MATCH or DIFFER.

| Outcome | Cases |
| --- | ---: |
| Strict pass in run, VM and embedded | 134 |
| Strict failure, VM and embedded only | 1 |
| Skipped by `SKIPIF` | 3 |
| Total selected | 138 |

Stock exited 0 for 133 cases and 255 for two. Both exit-255 cases passed
strictly in all three modes. `bug74950` ends with an uncaught `Exception`
from the `SimpleXMLElement` constructor. `XML_OPTION_PARSE_HUGE_during_parsing`
ends with an uncaught `Error` raised when a handler changes a parser option
during parsing.

## Diagnostics

`simplexml/tests/012` passed in `phpc run`. Pack and the embedded link
both exited 1 with empty stdout and
`phpc: cannot pack __halt_compiler() payloads` on stderr. The program calls
`__HALT_COMPILER()` after its last statement. This is the same rejection
reported for `ns_080` in the [Zend names run](../zend-names/README.md).
It does not enter the driver's exit-255 diagnostic comparison, so the
verdict is `FAIL`.

Three `SKIPIF` sections skipped on the SDK. Names omit `.phpt`.

| Case | Skip message |
| --- | --- |
| `libxml/tests/bug54138_2` | `skip this test is for LIBXML_BIGLINES being undefined` |
| `xml/tests/bug32001b` | `skip libxml2 does not support EUC-JP encoding` |
| `xml/tests/xml007` | `skip strtoupper on non-ascii not supported on this platform` |

## Frozen SDK result

The offline run on 2026-12-19 ran from 19:33:47 to 20:04:05 UTC on macOS
27.2.1 arm64. That time includes waiting for a shared run slot. The
checkout was `6b6dcc13d1df606c95799e6a21c18012e7198da3`. The
[driver](../../phpt.py) last changed in
`0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`. Compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` ran with the full
`phpc-8.4.29-darwin-aarch64-v2` SDK and PHP 8.4.29 NTS. The SDK reported
libxml2 2.9.13 (`LIBXML_LOADED_VERSION` 20913) and iconv 1.11. The host
also ran other agents. The 1-minute load average was about 230 when the
run was queued. The 30-second timeout was never reached.

Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The report's SDK fingerprint matched the
[Zend names run](../zend-names/README.md). The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons do
not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The candidate pool is the 241-path `xml-family` scope from the
[unmeasured inventory](../../census/candidates/README.md) at `53a1c40`.
It covers `ext/libxml` (30), `ext/simplexml` (72), `ext/xml` (53),
`ext/xmlreader` (47) and `ext/xmlwriter` (39). None of the 241 paths is
claimed by the upstream, stdlib or shard manifests. Static tiers served
only as hints.

I read every executable section of all 241 files. The
[driver](../../phpt.py) stages only literal `.inc`, `.ini` and `.txt`
fixtures, and only from `FILE`. So I deferred any case that reads or writes
files, includes fixtures or needs `INI`, before execution. That excluded
89 cases.

| Reason | Count | Files under `ext/` |
| --- | ---: | --- |
| `INI` lowers `memory_limit`, sets `open_basedir` or enables OPcache | 21 | `libxml/bug61367-{read,read_2,write}`, `simplexml/oom_{array_cast,json_encode,tostring,xpath}`, `simplexml/simplexml_load_class_constants`, `xml/{bug81481,gh14124,gh14637}`, `xml/oom_xml_parse_{attributes,into_struct,ns}`, `xmlreader/oom_xmlreader_{getattribute,getattributeno,getattributens,lookupnamespace,readinnerxml,readouterxml,readstring}` |
| Creates, writes or deletes files, or has `CLEAN` | 36 | `libxml/{bug79191,libxml_disable_entity_loader,libxml_disable_entity_loader_2,libxml_entity_loading_disabled_by_default,libxml_set_external_entity_loader_variation2}`, `simplexml/{SimpleXMLElement_asXML_fragment_filename,libxml_global_state_entity_loader_bypass,simplexml_import_new_dom}`, `xmlreader/{002,003,003-get-errors,003-mb,003-move-errors,004,007,008,014,015,015-get-errors,015-move-errors}`, `xmlreader/{fromUri_custom_constructor,fromUri_custom_constructor_error,libxml_global_state_entity_loader_bypass,static}`, `xmlwriter/{001,004,005,005-mb,006,010,OO_001,OO_004,OO_005,OO_006,bug79029,xmlwriter_set_indent_string_basic_001}` |
| Reads its own source, a data fixture or a missing path, or includes a `.inc` fixture | 32 | `libxml/{004,bug69753,bug69753-mb,libxml_set_external_entity_loader_variation1}`, `simplexml/{000,001,001-mb,SimpleXMLElement_addAttribute_basic,bug24392,bug79971_1,gh17153,simplexml_import_old_dom,simplexml_load_file}`, `xml/{bug26614,bug26614_libxml_gte2_11,bug26614_libxml_pre2_11,xml001,xml002,xml003,xml004,xml_closures_001}`, `xml/{xml_error_string_basic_expat,xml_error_string_basic_libxml,xml_set_start_namespace_decl_handler_basic_expat,xml_set_start_namespace_decl_handler_basic_libxml}`, `xmlreader/{012,013,bug71805,bug73053,bug73246,invalid_encoding,open_error}` |

The remaining 152 files had only `TEST`, `EXTENSIONS`, `FILE`, one
`EXPECT` or `EXPECTF` and optional `CREDITS` or `SKIPIF`. I deferred 14 of
them after review.

| Reason | Files under `ext/` |
| --- | --- |
| Starts a local HTTP server or a PTY process | `libxml/bug51903`, `libxml/libxml_get_external_entity_loader_error_callback_name` |
| `SKIPIF` depends on online-test variables or Windows | `libxml/bug76777`, `xmlreader/bug70309` |
| `SKIPIF` requires an unstaged `.inc` fixture | `xml/gh14834`, `xml/gh20439_2`, `xml/xml_error_string_libxml_codes` |
| Declares an external entity for `/etc/passwd` | `simplexml/xml_parsing_LIBXML_NO_XXE` |
| Builds two 5 MB element names and parses them four times | `xml/XML_OPTION_PARSE_HUGE` |
| Opens missing relative schema files | `xmlreader/setSchema_error` |
| Opens a filesystem URI for writing | `xmlwriter/bug48204`, `xmlwriter/xmlwriter_open_uri_error_{003,004,005}` |

The remaining 138 are frozen in inventory order in the
[manifest](php-8.4.29.sha256), below the 160-case cap. By directory they
cover `ext/libxml` (15), `ext/simplexml` (54), `ext/xml` (31),
`ext/xmlreader` (15) and `ext/xmlwriter` (23).

Of the 138 selected files, 80 use `EXPECT` and 41 use `EXPECTF` without
`SKIPIF`. Seventeen add a `SKIPIF` and nine add `CREDITS`. Each `SKIPIF`
checks the integer size, a libxml constant or version, a method, an encoding
or `xml_parser_create_ns()`. No selected file has `INI`, `ENV`, `ARGS`,
`STDIN`, `CLEAN` or `EXPECTREGEX`. Their `EXTENSIONS` sections name
`dom`, `iconv`, `libxml`, `simplexml`, `xml`, `xmlreader` and `xmlwriter`,
all in the SDK.

No selected program reads or writes the filesystem, opens sockets or starts
processes. Streams stay in memory or on standard output: `php://memory`,
`php://temp`, `php://output` and `php://input`. Two programs register a
user stream wrapper whose `stream_open` fails without touching files
(`libxml/bug54440`, `libxml/libxml_set_streams_context_overwrite`).
`simplexml/gh12929` registers `SimpleXMLIterator` and `SimpleXMLElement` as
wrappers and expects constructor errors. External entity loaders return
in-memory streams or `null`, and `xml/bug71592` rejects its external
entity in the handler. DOCTYPE references to `notfound.dtd`, `nbsp.dtd`
and HTTP system identifiers are not loaded.

A few programs depend on the build or create larger inputs.
`libxml/bug54138` builds a 65,535-line document. `simplexml/bug42369`
converts an element to a string in two 100,000-iteration loops.
`xml/bug32001` and `xml/bug32001b` convert inputs with `iconv`. They
print the libxml2 version, and `bug32001b` relies on its encodings being
available. `simplexml/gh18597` depends on the available system encodings,
but only prints `Done`. `xmlreader/expand` and `xmlreader/gh19098` combine
XMLReader with DOM.

The cases cover libxml error collection and entity loaders, SimpleXML
traversal, attributes, namespaces, XPath, casts, iterators and clones, the
xml parser's handlers, options and struct output, XMLReader string and
stream sources, virtual properties and custom constructors, and XMLWriter
memory and stream output.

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
scratch=$(mktemp -d /private/tmp/xml-family.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/xml-family/php-8.4.29.sha256
report="${PRIVATE:?}/xml-family.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
fd2034cc8cd15ab720a0cb008ab3b76d9fb5e2424b5eaa244a6ae2766e3aed05  $manifest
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
test "$#" -eq 138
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

Expect driver exit 1 with the counts above. Exit 0 would still permit
skips and unsupported cases, so check the counts. Exit 2 indicates a
selection, argument or preflight error.
