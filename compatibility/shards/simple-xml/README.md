# In-memory XML on PHP 8.4.29

**139 of 140 tests passed all three comparisons.** Stock PHP 8.4.29 NTS
met all 140 expectations. `phpc run` matched all 140. The relocatable VM
and linked embedded executable each ran 139 tests and matched stock on
exit status, stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The strict matches cover 94 SimpleXML, 18 XML parser, 15 XMLReader and
12 XMLWriter tests.

The [driver](../../phpt.py) exited 1. The single failure,
`ext/xml/tests/bug78563_final.phpt`, tries to extend the final class
`XMLParser`. Stock and `phpc run` exited 255. VM packing matched the stock
diagnostic exactly and produced no bundle. Embedded linking also exited
255 with the final-class error. Neither target executed. The driver
records `pack_diagnostic=MATCH` and verdict `FAIL` because both stages
failed. The [census classifier](../../census/evidence.py) counts this as
one `harness_error`, outside tested agreement. There were no skips,
unsupported cases, timeouts or expectation-only matches.

Stock exited 0 on 133 paths and 255 on seven. The six other fatal errors
matched during execution in all modes. SimpleXML rejects iteration by
reference and property access on an uninitialized object. XML rejects
recursive parsing, cloning and serialization of a parser. XMLReader
rejects cloning. Ten PHPTs expect warnings, including malformed XML,
parser depth truncation and failed DOM expansion. Two expect PHP 8.4
deprecations for `xml_set_object()` and a non-callable handler string.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, driver checkout
`119220217ddfbcbe7d8a23659d188b66b1f76120`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK. The compiler, SDK archive and manifest
hashes below matched before and after the run. The report's SDK fingerprint
matched the [SPL collections run](../spl-collections/README.md). Every
whole-file SHA-256 matched the tagged inventory, checkout and report.
This sample measures behavioral agreement on this build. Native dispatch,
Linux verification and [census registration](../../census/README.md#register-a-reviewed-selection)
remain outside this review.

## Selection and review

I fixed the rule and [manifest](php-8.4.29.sha256) before measurement.
Start in [inventory order](../../census/README.md#verify-the-inventory)
under the four `ext/<extension>/tests/` prefixes at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Apply these
filters in order. Each excluded path counts once.

1. Remove paths in the [twelve registered selections](../../census/README.md#twelve-report-snapshot)
   at `119220217ddfbcbe7d8a23659d188b66b1f76120`. Only
   `ext/simplexml/tests/SimpleXMLElement_xpath.phpt` overlaps, in
   [upstream](../../upstream/php-8.4.29.sha256).
2. Keep only files with headers from `TEST`, `EXTENSIONS`, `DESCRIPTION`,
   `CREDITS`, `FILE`, `EXPECT` and `EXPECTF`. This leaves out conditional
   skips, cleanup programs and per-test INI settings.
3. Screen out potential external dependencies using the case-insensitive
   Python bytes regex below on the whole file, including comments and
   expectations. This conservative filter can exclude harmless mentions.
4. Defer files larger than 900 bytes, including expected output, to bound
   manual review. Read all sections of the remaining 160 files and apply
   the 20 deferrals below. Keep all other paths in their original order.

~~~text
\b(?:require|include)(?:_once)?\b|__DIR__|__FILE__|load_file|openuri|(?:->|::)open\s*\(|file_put_contents|file_get_contents|fopen\s*\(|fromuri|touri|fromstream|tostream
~~~

| Extension | In scope | Claimed | Other sections | Regex | Over 900 bytes | Reviewed | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| simplexml | 167 | 1 | 11 | 10 | 40 | 105 | 11 | 94 |
| xml | 72 | 0 | 30 | 2 | 20 | 20 | 1 | 19 |
| xmlreader | 62 | 0 | 24 | 15 | 6 | 17 | 2 | 15 |
| xmlwriter | 51 | 0 | 2 | 19 | 12 | 18 | 6 | 12 |
| Total | 352 | 1 | 67 | 46 | 78 | 160 | 20 | 140 |

### Deferrals after manual review

Names omit `.phpt`.

- **SimpleXML.** `005`, `008`, `009`, `009b` and `023` name external DTDs
  (`notfound.dtd` or `nbsp.dtd`). `012` contains a `__HALT_COMPILER()`
  payload that the VM packer rejects. `bug42369` runs two 100,000-iteration
  loops to probe a leak. `gh12192` and `gh12208` can produce unbounded
  output if iterator progress regresses. `gh17409` recursively merges
  process globals. `gh18597` depends on available system encodings.
- **XML.** `bug71592` declares an external HTTP entity, even though its
  handler is intended to refuse it.
- **XMLReader.** `setSchema_error` names missing, empty and malformed
  schema files outside the PHPT. `var_dump` prints a base URI that
  depends on the working directory.
- **XMLWriter.** `004` writes, hashes and deletes a file. `bug48204`
  constructs a file URI using the platform path limit.
  `xmlwriter_open_uri_error_001`, `_003`, `_004` and `_005` exercise URI
  destinations (empty, missing directory or filesystem root). All six
  use the procedural `xmlwriter_open_uri` spelling.

### Executable inputs

I inspected every candidate and its dependencies. The 140 pins each
contain one `TEST` and one executable `FILE`. They use 113 `EXPECT` and
27 `EXPECTF` sections, 137 `EXTENSIONS` and eight `CREDITS`. The driver
found no fixture files or included modules. The full SDK supplies the XML
extensions, libxml, DOM, SPL, Reflection and JSON. No selected program
needs network access, files, subprocesses, setup or cleanup.

The sample covers node access and mutation, XPath, namespace handling,
DOM imports, parser callbacks, cursor movement and memory buffers.
`xml/bug30875` and `xmlreader/bug42139` expand only short internal entities.
`xmlreader/005` toggles substitution on a document with no entities.
`xml/bug65236` feeds the parser exactly 1,000 opening tags.
`xml/set_handler_trampoline` passes a stylesheet name as callback data.
`xmlwriter/xmlwriter_write_dtd_basic_001` emits a declaration into memory.
Neither loads an external resource. Namespace URLs and links in text or
attributes are literal data.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](../../../website/src/content/docs/guides/executable.md)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~bash
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/simple-xml.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/simple-xml/php-8.4.29.sha256
report="${PRIVATE:?}/simple-xml.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
51d3026b032553f41c47fd1f601e14394117bb456ce8a99c8110b2236de129d0  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
shards=compatibility/shards
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  "$shards"/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29.sha256 \
  "$shards"/{date-values,language-classes,reflection-symbols}/php-8.4.29.sha256 \
  "$shards"/{spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 140
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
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

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
