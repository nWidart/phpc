# PHP 8.4.29 additional array tests, second batch

**122 of 123 tests matched stock in all three modes.** Stock PHP 8.4.29
met all 123 expectations and exited 0 every time. `phpc run` matched stock
in all 123 cases. The relocatable VM and linked embedded program matched
stock exit status, stdout and stderr in 122 cases under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one `FAIL` result, `array_walk_closure`, whose
verdict is `EXPECTATION_MATCH`. No case was skipped, unsupported or timed
out, and pack reported no diagnostics.

| Directory under `ext/standard/tests/array/` | Selected | Strict passes | Expectation-only matches |
| --- | ---: | ---: | ---: |
| direct children | 108 | 107 | 1 |
| `range/` | 15 | 15 | 0 |
| Total | 123 | 122 | 1 |

## Diagnostics

`array_walk_closure` dumps the trace of an exception thrown inside a
closure. The trace holds the closure name, `{closure:<file>:<line>}`, which
contains the path of the entry file. Stock printed `string(115)` for that
name. The VM and embedded targets printed `string(45)` for the same
displayed path. The driver rewrites candidate paths to the stock path but
does not rewrite `var_dump()` lengths. The upstream `EXPECTF` accepts both
lengths, so both targets matched the expectation. Exit codes and stderr were
unchanged. This is the shorter relocated runtime path already described for
[`spl-extra`](../spl-extra/README.md#diagnostics) and
[#308](https://github.com/nWidart/phpc/issues/308). The result is kept.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at repository revision
`5496a8141dc1e18217bcc6a5644694ddae0195a7`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 02:53 to 02:57 UTC on a shared host. Load
average was 4.8 (one-minute) and 4.1 (five-minute) at driver start, and
2.1 and 3.2 at the end. No local compiler build or benchmark was running.
A self-hosted PHP compatibility CI job for another branch was running in
a virtual machine on the same host.

Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 283 `array-extra` candidates that remained after the
[first batch](../array-extra/README.md). Its expanded `--list` output has
SHA-256 `5bf39b83faa53848390fa2792c5b95f1094a70b2612602e1385222ba40872ae2`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. The pool has 122 ready, 128 review and 33 blocked
paths. None of its paths appears in another manifest.

The 44 first-batch deferrals stay deferred for the reasons that batch
lists. The 33 blocked paths stay out: 27 contain lines such as
`--heredoc--` or `--resource--` that the driver reads as unknown section
headers, 5 need `zend_test`, `gmp` or `ffi`, and `bug24198` has a malformed
`--TEST--` header. I reviewed the other 206 paths in pool order, with every
executable section, and applied the first batch's rules. This selected
123 paths. I froze the [manifest](php-8.4.29.sha256) before execution and
deferred the following 83 paths. Names omit `ext/standard/tests/array/`
and `.phpt`.

| Reason | Files |
| --- | --- |
| Opens the entry file as a stream or lists the working directory (48) | `array_column_basic`, `array_combine_variation4`, `array_combine_variation5`, `array_diff_assoc_variation1`, `array_diff_assoc_variation2`, `array_diff_variation1`, `array_diff_variation2`, `array_diff_variation8`, `array_intersect_assoc_variation1`, `array_intersect_assoc_variation2`, `array_intersect_assoc_variation7`, `array_intersect_assoc_variation8`, `array_intersect_variation1`, `array_intersect_variation2`, `array_intersect_variation7`, `array_intersect_variation8`, `array_key_exists_variation1`, `array_map_variation4`, `array_map_variation5`, `array_merge_recursive_variation1`, `array_merge_recursive_variation2`, `array_merge_recursive_variation4`, `array_merge_recursive_variation5`, `array_merge_variation1` through `3`, `array_pad_variation3`, `array_push_variation2`, `array_reverse_variation3` through `5`, `array_search_variation4`, `array_shift_variation2`, `array_unique_variation3`, `array_unique_variation4`, `array_unshift_variation2`, `array_unshift_variation4`, `array_unshift_variation5`, `array_values_variation`, `array_values_variation2`, `array_values_variation_64bit`, `count_recursive`, `current_variation2`, `end`, `end_64bit`, `in_array_variation4`, `natcasesort_variation2`, `sizeof_variation2` |
| Writes and deletes a file, with a CLEAN section | `array_count_values_variation` |
| Calls `shuffle()` or `array_rand()` | `array_rand_variation3` through `6`, `shuffle_basic1`, `shuffle_variation3` through `5` |
| Primarily scalar `max()` or `min()` comparisons | `max`, `max_basiclong_64bit`, `max_int_float_optimisation`, `max_variation1`, `min`, `min_basiclong_64bit`, `min_int_float_optimisation`, `min_variation1` |
| Skips on 64-bit hosts | `bug35014`, `natcasesort_variation3`, `range/bug41121`, `range/range_variation1`, `rsort_variation3` |
| Nests 30,000 arrays to hit `zend.max_allowed_stack_size=256K`; skips under ASAN | `count_recursive_stack_limit`, `gh23111`, `gh23113`, `gh23115` |
| Includes the separate `data.inc` fixture | `001`, `002`, `003` |
| Exhausts a small `memory_limit` | `gh25311`, `oom_array_chunk`, `oom_array_map_zip` |
| Asks `array_fill()` for 2,147,483,647 elements | `array_fill_error2` |
| Uses `$GLOBALS` as a mutation target | `bug31158` |
| Depends on installed locales | `locale_sort` |

Each selected file has TEST, FILE and one expectation (91 EXPECT and 32
EXPECTF). Twenty set `precision=14` or `serialize_precision=14`, and
`array_sum` also sets `memory_limit=128M`. `bug35014_64bit` and
`range/range_variation1_64bit` have a SKIPIF that only skips 32-bit builds. Two have a CREDITS section. No
selected test has EXTENSIONS, ARGS, STDIN, ENV or CLEAN.

The programs use fixed inputs and SDK built-ins, including PCRE in
`bug34066` and `bug34066_1`. `key_exists_variation2` opens only a
`php://memory` stream. The largest arrays are the two 100,000-element
arrays in `array_sum`. No selected test opens files or directories, reads
the environment, includes other files, starts processes or uses the
network. Comparators and callbacks print fixed text or modify only the
test's own arrays and objects.

The cases cover sorting with each flag over integer, float, string,
object and nested arrays, user comparators in `usort()` and `uasort()`,
`array_walk()` and `array_walk_recursive()` callbacks with closures, extra
or missing parameters and nested key prefixes, and set operations across
mixed key types. They also cover `range()` with integer, float, numeric
string, character, null, NAN and INF inputs and step errors, and internal
pointer movement in `array_shift()`, `array_pop()`, `current()` and `key()`.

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
scratch=$(mktemp -d /private/tmp/array-extra-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/array-extra-2/php-8.4.29.sha256
report="${PRIVATE:?}/array-extra-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
0d273fae7c543f5cc34957e7d5c87745ccaea4651c52f2b7a4a427312d599cd3  $manifest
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
test "$#" -eq 123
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
