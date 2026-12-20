# PHP 8.4.29 SPL extras, second batch

**27 of 29 tests matched stock in all three modes.** `phpc run` matched
stock on all 29 tests. The relocatable VM and the linked embedded program
each matched stock exit status, stdout and stderr on 28 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with two strict failures. `bug46051` is an
expectation-only match (`EXPECTATION_MATCH`). `gh10519` is a known upstream
failure (`XFAIL`). No cases were skipped, unsupported by the driver or
timed out. No case failed before VM or embedded execution.

Only 29 of the 203 remaining candidates were safe to select. Most of the
pool reads or writes files on disk. The deferrals are listed below.

| Stock exit | Selected | Strict passes | Expectation-only matches | XFAIL |
| --- | ---: | ---: | ---: | ---: |
| 0 | 28 | 26 | 1 | 1 |
| 255 | 1 | 1 | 0 | 0 |

## Diagnostics

`bug46051` dumps the script path from `SplFileInfo::getPathName()`. The VM
and embedded stdout differed from stock only in the `var_dump()` string
length. Stock printed `string(79)` and both targets printed `string(22)`
for the same rewritten path. The driver rewrites paths but does not
rewrite these lengths. The upstream `EXPECTF` section accepts both
lengths. `phpc run` matched stock. The same difference appears in the
[first batch](../spl-extra/README.md#diagnostics) and the
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
The driver reports only the first difference in each mode. The expected
output has one line and the reported line covers it.

`gh10519` has an upstream `XFAIL` section, "The fix for this was bad".
Stock PHP missed the expectation, as upstream predicts. `phpc run`, the VM
and the embedded program each matched the stock transcript exactly.

`bug79710` was a strict pass with stock exit 255. A destructor calls
`flock()` on an `SplTempFileObject` that was already destroyed and leaves
the `Error` uncaught.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `f83d035554e7475819a4b9282787d7a2b7eeb9a9`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 03:47 to 03:48 UTC on a shared host with load
average near 4.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch or memory safety.

## Selection and manual review

The pool is the 203 `spl-extra` candidates that remained after the
[first batch](../spl-extra/README.md). Its expanded `--list` output has
SHA-256 `2679c29415d41748f5a59953c566649cc2f0344ca279d6d0cb0a258a5ac6c5bd`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I regenerated the list on `origin/main` at `f83d035`
and it was byte-identical. The pool has 24 ready, 158 review and 21
blocked paths. None of its paths appears in another manifest.

I reviewed every path in inventory order. The lister's tiers and static
flags served only as hints. A `filesystem` flag did not defer a test on
its own: I selected such a test when its program never touches the disk.

1. Keep the 16 first-batch deferrals with that batch's reasons.
2. Defer the 21 blocked paths.
3. Read the `FILE` section, any `INI`, `SKIPIF`, `XFAIL` or `CLEAN`
   section, and the dependencies of the other 166 paths. Defer 137 of
   them for the reasons below.

I froze the [manifest](php-8.4.29.sha256) before running any case. Names
omit `ext/spl/tests/` and `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Creates, writes or removes files or directories | 61 | `DirectoryIterator_getBasename_basic_test`, `DirectoryIterator_getExtension_basic`, `DirectoryIterator_getGroup_basic`, `DirectoryIterator_getInode_basic`, `DirectoryIterator_getOwner_basic`, `RecursiveDirectoryIterator_getSubPath_basic`, `RecursiveDirectoryIterator_getSubPathname_basic`, `RecursiveDirectoryIterator_hasChildren`, `SplFileInfo_getExtension_basic-win32`, `SplFileInfo_getExtension_basic`, `SplFileInfo_getGroup_basic`, `SplFileInfo_getInode_basic`, `SplFileInfo_getOwner_basic`, `SplFileInfo_getPerms_basic`, `SplFileObject/SplFileObject_fgetcsv_basic`, `SplFileObject/SplFileObject_fgetcsv_delimiter_basic`, `SplFileObject/SplFileObject_fgetcsv_delimiter_error`, `SplFileObject/SplFileObject_fgetcsv_enclosure_basic`, `SplFileObject/SplFileObject_fgetcsv_enclosure_error`, `SplFileObject/SplFileObject_fgetcsv_escape_basic`, `SplFileObject/SplFileObject_fgetcsv_escape_default`, `SplFileObject/SplFileObject_fgetcsv_escape_error`, `SplFileObject/SplFileObject_fputcsv`, `SplFileObject/SplFileObject_fputcsv_002`, `SplFileObject/SplFileObject_fputcsv_variation1`, `SplFileObject/SplFileObject_fputcsv_variation5` to `variation8`, `SplFileObject/SplFileObject_fputcsv_variation10` to `variation14`, `SplFileObject/SplFileObject_fwrite_variation_001`, `SplFileObject/SplFileObject_fwrite_variation_002`, `SplFileObject/SplFileObject_getflags_basic`, `SplFileObject/SplFileObject_getflags_error001`, `SplFileObject/SplFileObject_setCsvControl_basic`, `SplFileObject/SplFileObject_setCsvControl_error001`, `SplFileObject/SplFileObject_setCsvControl_error002`, `SplFileObject/SplFileObject_setCsvControl_variation001`, `SplFileObject/bug77024`, `SplFileObject/bug81477`, `SplFileObject/fileobject_005`, `bug42364`, `bug51068`, `bug64228`, `bug65069`, `bug66405`, `bug68557`, `bug68825`, `bug69181`, `bug77263`, `bug78863`, `dit_004`, `filesystemiterator_no_skip_dots`, `gh12721`, `gh16604_2`, `spl_fileinfo_getextension_leadingdot`, `spl_fileinfo_getlinktarget_basic` |
| Opens its own script | 33 | `SplFileInfo_setFileClass_basic`, `SplFileObject/SplFileObject_current_basic`, `SplFileObject/SplFileObject_current_variation001`, `SplFileObject/SplFileObject_getCurrentLine_invalid_override`, `SplFileObject/SplFileObject_getchildren_basic`, `SplFileObject/SplFileObject_getflags_variation001`, `SplFileObject/SplFileObject_haschildren_basic`, `SplFileObject/SplFileObject_key_basic`, `SplFileObject/SplFileObject_key_error001`, `SplFileObject/SplFileObject_key_error002`, `SplFileObject/SplFileObject_next_basic`, `SplFileObject/SplFileObject_next_variation001`, `SplFileObject/SplFileObject_next_variation002`, `SplFileObject/SplFileObject_rewind_basic`, `SplFileObject/SplFileObject_rewind_variation001`, `SplFileObject/SplFileObject_seek_basic`, `SplFileObject/SplFileObject_seek_error002`, `SplFileObject/SplFileObject_seek_error_001`, `SplFileObject/bug46053`, `SplFileObject/bug52573`, `SplFileObject/bug64782`, `SplFileObject/bug65545`, `SplFileObject/bug67805`, `SplFileObject/bug72884`, `SplFileObject/fileobject_checktype_basic`, `SplFileObject/fileobject_getbasename_basic`, `SplFileObject/fileobject_getcurrentline_basic`, `SplFileObject/fileobject_setmaxlinelen_error001`, `bug62978`, `bug72888`, `bug81691`, `gh16477`, `gh9883` |
| Lists or globs the test or working directory | 17 | `DirectoryIterator_by_reference`, `GlobIterator_internal_null_pointer`, `bug47534`, `bug55701`, `bug61418`, `bug62433`, `bug67359`, `bug70561`, `bug80724`, `dit_001`, `dit_001_noglob`, `dit_002`, `dit_003`, `dit_005`, `dit_006`, `filesystemiterator_leak`, `gh20678` |
| Reads a fixture file beside the test | 10 | `SplFileObject/SplFileObject_fflush_basic_001`, `SplFileObject/SplFileObject_fpassthru_basic`, `SplFileObject/SplFileObject_fscanf_basic`, `SplFileObject/SplFileObject_fstat_with_basic_fstat_disabled`, `SplFileObject/SplFileObject_getCsvControl_basic_001`, `SplFileObject/bug46569`, `SplFileObject/bug62004`, `SplFileObject/fileobject_002`, `SplFileObject/fileobject_003`, `SplFileObject/gh8121` |
| Includes a file or autoloads from the test directory | 6 | `SplFileObject/fileobject_004`, `array_013`, `dualiterator_001`, `spl_autoload_call_basic`, `spl_autoload_leading_backslash`, `spl_autoload_warn_on_false_do_throw` |
| `error_reporting` expression outside the embedded runtime profile | 6 | `bug66127`, `recursive_tree_iterator_002`, `recursive_tree_iterator_004`, `recursive_tree_iterator_005`, `recursive_tree_iterator_007`, `recursive_tree_iterator_008` |
| Stats or resolves a path on disk | 2 | `DirectoryIterator_getInode_error`, `bug48361` |
| Prints a `uniqid()` value | 1 | `bug65328` |
| Exhausts a 2 MiB `memory_limit` | 1 | `gh14639` |

The lister blocked 21 paths. Fifteen set `include_path` in INI: the
`spl_autoload_001` and `spl_autoload_003` to `spl_autoload_011` tests and
five `SplFileObject` tests (`SplFileObject_setCsvControl_error003`,
`fileobject_getfileinfo_basic`, `fileobject_getmaxlinelen_basic`,
`fileobject_getsize_basic`, `fileobject_setmaxlinelen_basic`). Two use an
unsupported resource section (`class_implements_variation1`,
`class_uses_variation1`). Four set a PHAR or PCRE directive (`bug70868`,
`gh14290`, `gh14687`, `gh17225`).

The 16 first-batch deferrals keep their reasons. Four list the working
directory, four stat a relative path, three rely on the default
`spl_autoload()` include-path search, three evaluate PHP source and two
need dom or simplexml.

The selected programs use fixed inputs and SDK built-ins:

- Eight tests the first batch left out at its cap: `spl_classes`,
  `spl_heap_count_basic`, `spl_heap_iteration_error`, `spl_object_id`,
  `spl_pq_top_basic`, `spl_pq_top_error_corrupt`, `unserialize` and
  `unserialize_errors`.
- Five `SplFileInfo` tests that build objects from the script path
  without opening, statting or resolving it: `SplFileInfo_setFileClass_error`,
  `SplFileInfo_setInfoClass_basic`, `SplFileInfo_setInfoClass_error`,
  `bug62328` and `bug69264`. In `bug46051`, `openFile()` fails argument
  validation before it opens the file.
- `SplFileObject/bug79710` and `gh17463` use only `SplTempFileObject`.
  `fixedarray_003` opens `php://memory` only to use it as an invalid offset.
  `SplFileObject/SplFileObject_ftruncate_error_001` opens a userspace
  stream wrapper that does no I/O.
- `heap_003`, `heap_005` and `heap_006` shuffle their input, but the heap
  prints it in sorted order. `bug80111` shuffles a string of identical
  characters. `gh18018` calls `random_int(1, 1)`. Their output does not
  depend on the random values.
- Five tests have INI accepted by the embedded runtime profile:
  `zend.enable_gc=1` for `SplObjectStorage/bug65967`,
  `SplObjectStorage/bug69108`, `SplObjectStorage/bug69227` and `bug63680`,
  and `error_reporting=2047` for `array_006`. The largest loop, in
  `bug69108`, serializes 10,000 objects.
- `gh10519` has an `XFAIL` section and prints `json_encode()` output from
  a `RecursiveArrayIterator`.

No selected test needs external files, processes or network access.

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
scratch=$(mktemp -d /private/tmp/spl-extra-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/spl-extra-2/php-8.4.29.sha256
report="${PRIVATE:?}/spl-extra-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
ab598d7eb524c2b42263741150764c9d492e9b83b33edc50f0c901afb2362fef  $manifest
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
test "$#" -eq 29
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
