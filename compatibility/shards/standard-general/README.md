# PHP 8.4.29 general standard functions

**96 of 98 tests matched stock in all three modes.** Stock PHP met all 98
expectations. `phpc run` matched all 98. The relocatable VM and linked
embedded program each matched 96 under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with two strict failures. No cases were skipped,
unsupported by the driver, timed out or rejected at pack time.
`pack_diagnostics` recorded no MATCH or DIFFER.

| Stock exit | Selected | Strict passes | Strict failures |
| --- | ---: | ---: | ---: |
| 0 | 90 | 88 | 2 |
| 255 | 8 | 8 | 0 |

## Diagnostics

`error_clear_last` and `error_get_last` passed in `phpc run`. VM and
embedded dumped the `file` entry of `error_get_last()` with a shorter
string length than stock. Stock printed the length of the full work
directory path. VM and embedded printed the length under the `/__phpc__`
root. The driver translates that root back to the work directory but
leaves the length unchanged. Both modes still satisfied the EXPECTF
pattern, so each verdict is `EXPECTATION_MATCH`. Both remain strict
failures. They resemble the relocated paths tracked in
[issue 308](https://github.com/nWidart/phpc/issues/308).

The eight strict passes with exit 255 end in an error during execution.
`escapeshellarg_bug71039` and `escapeshellcmd_bug71039` reject a NUL byte.
`sleep_error` and `usleep_error` reject negative durations. The four
`register_shutdown_functions_without_previous_call_frame_*` cases call
`func_get_args`, `func_num_args`, `func_get_arg` or `forward_static_call`
from a shutdown callback without a calling frame.

## Frozen SDK result

The offline run on 2026-12-19 ran from 20:08:59 to 20:18:10 UTC on macOS
27.2.1 arm64. The checkout was `6b6dcc13d1df606c95799e6a21c18012e7198da3`.
The [driver](../../phpt.py) last changed in
`0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`. Compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` ran with the full
`phpc-8.4.29-darwin-aarch64-v2` SDK and PHP 8.4.29 NTS. The host also ran
other agents. The 1-minute load average was about 47 at the start and 19
at the end. The 30-second timeout was never reached.

An earlier run of 96 of these files gave the same two failures. I then
found that two deferrals rested on static hints alone, added
`bug76643` and `parse_ini_string_001` after reading them, and ran the full
manifest again. This report describes the second run only.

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
The candidate pool is the `standard-general` scope of the
[unmeasured candidate list](../../census/candidates/README.md): 315 direct
PHPT children of `ext/standard/tests/general_functions/` that no registered
selection claims. Static tiers served only as hints.

The pool takes candidates with `TEST`, `FILE` and one `EXPECT` or
`EXPECTF`, optionally with `CREDITS` or `DESCRIPTION`, and at most one more
section. That section may be `SKIPIF` (53 files) or an `INI` section that
sets only `precision` or `serialize_precision` (7 files). With 146 files
that have no extra section, the pool holds 206. The other 109 candidates
were excluded without review. They have `CGI`, `POST`, `ARGS`, `ENV`,
`EXTENSIONS`, `CLEAN`, `CONFLICTS` or `EXPECTREGEX` sections, other `INI`
directives, or both `INI` and `SKIPIF`.

I read every section of the 206 pool files and deferred 108 before
execution. The remaining 98 are frozen in inventory order in the
[manifest](php-8.4.29.sha256). Names omit `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Skips on 64-bit macOS: 32-bit, Windows or Linux only | 16 | `bug44295-win`, `bug69646`, `bug78569`, `escapeshellarg_basic-win32`, `escapeshellarg_basic-win32-mb`, `escapeshellarg_variation1-win32`, `escapeshellcmd-win32`, `gettype_settype_variation3`, `gh10239_1`, `gh10239_2`, `ghsa-wxf2-5vpc-9r32-win32-dbcs`, `intval`, `is_float`, `is_int`, `proc_nice_basic-win`, `var_export_basic1_32` |
| Starts processes, changes the environment or process priority | 31 | `bug34794`, `bug39322`, `bug44667`, `bug49847`, `bug50690`, `bug50732`, `bug70018`, `bug72306`, `bug79254`, `gh12655`, `getmypid_basic`, `proc_nice_basic`, `proc_nice_variation2`, `proc_nice_variation5`, `proc_open`, `proc_open-mb0`, `proc_open-mb1`, `proc_open02`, `proc_open_array`, `proc_open_descriptor_0_setup_failure`, `proc_open_fd_leak_on_setup_failure`, `proc_open_null`, `proc_open_pipes1`, `proc_open_pipes2`, `proc_open_pipes3`, `proc_open_redirect`, `proc_open_socket_descriptor_0_setup_failure`, `proc_open_sockets1`, `proc_open_sockets2`, `proc_open_sockets3`, `putenv` |
| Reads or writes files, directories or stderr, including its own script or a missing path | 30 | `005`, `bug40752`, `bug41445`, `bug41445_1`, `bug44295`, `bug49692`, `bug52138`, `bug73973`, `escapeshellarg_variation1`, `floatval`, `floatval_variation1`, `get_debug_type_basic`, `get_resource_type_basic`, `gettype_settype_basic`, `is_array`, `is_bool`, `is_callable_variation2`, `is_null`, `is_numeric`, `is_object`, `is_resource`, `is_resource_basic`, `is_scalar`, `is_string`, `isset_basic1`, `parse_ini_booleans`, `parse_ini_file`, `print_r`, `strval`, `type` |
| Needs host locales or the services database | 11 | `ghsa-m3cg-vcm6-v2vc`, `ghsa-m3cg-vcm6-v2vc-hang`, `ghsa-wxf2-5vpc-9r32`, `ghsa-wxf2-5vpc-9r32-bash`, `ghsa-wxf2-5vpc-9r32-bsd`, `ghsa-wxf2-5vpc-9r32-reverse`, `ghsa-wxf2-5vpc-9r32-reverse-gb18030`, `ghsa-wxf2-5vpc-9r32-utf8`, `getservbyname_basic`, `getservbyport_basic`, `getservbyport_variation1` |
| Prints host or build configuration | 6 | `bug67498`, `bug80771`, `get_loaded_extensions_basic`, `php_uname_basic`, `phpcredits`, `phpinfo` |
| Random, timing or load-dependent output | 6 | `getrusage_basic`, `rand`, `sleep_basic`, `sys_getloadavg`, `uniqid_basic`, `usleep_basic` |
| Evaluated PHP source | 2 | `bug35229`, `bug76717` |
| Large inputs under a lowered memory limit | 2 | `escapeshellarg_bug71270`, `escapeshellcmd_bug71270` |
| Loads a dynamic extension | 2 | `dl-001`, `dl-003` |
| Inspects `STDIN` | 1 | `boolval` |
| Expectation has a `--heredoc--` line the driver reads as a section | 1 | `intval_variation1` |

Of the 98 selected files, 75 use `EXPECT` and 23 use `EXPECTF`. Four add
`CREDITS`, four add `INI` and four add `SKIPIF`. `008` and
`floatval_basic` set `precision`. `var_export_basic3` and
`var_export_basic5` set `serialize_precision`. `var_export_basic1` skips
non-64-bit platforms, `escapeshellarg_basic` skips Windows, `getrusage`
checks that the function exists and `http_response_code` checks
`SKIP_REPEAT`. No selected program reads or writes files, opens sockets or
starts processes.

A few programs touch process state. `head`, `bug71891` and
`http_response_code` exercise headers, the header callback and the response
code after output has started. `bug76643` replaces `$_SERVER` and adds a URL
rewrite variable to literal HTML output. `ini_set_types` changes
`docref_root`, `html_errors`, `precision` and `user_agent` at runtime.
`getrusage` prints only the type of the result. Tick functions in
`bug41037`, `bug66094` and `closures_002` depend on the compiled statement
count. `debug_zval_dump_*` prints reference counts. `gh24743_2` uses a lazy
ghost from Reflection. `parse_ini_string_001`, the largest file at 12 KiB,
parses one fixed INI string twice.

The cases cover `var_export` and `debug_zval_dump`, `parse_ini_string`
scanner modes, callable resolution through `call_user_func`, `is_callable`
and `register_shutdown_function`, tick functions, `settype` with typed
properties, `error_get_last`, `escapeshellarg`, `intval` binary prefixes,
`array_is_list`, `levenshtein`, `quoted_printable_decode` and hashing.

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
scratch=$(mktemp -d /private/tmp/standard-general.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/standard-general/php-8.4.29.sha256
report="${PRIVATE:?}/standard-general.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
6268d3a4f2890ecfa904dfe617546e5f9ad041942ee366ae780610a787d8d245  $manifest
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
test "$#" -eq 98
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
