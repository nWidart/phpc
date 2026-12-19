# PHP 8.4.29 SPL iteration

**All 142 selected cases passed in all three modes.** Stock PHP met each
expectation. For every case, `phpc run`, relocatable VM and linked embedded
execution matched stock on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The offline driver
exited 0. There were no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

Stock exited 0 in 135 cases. In `gh24264_3`, `exit(1)` inside `getChildren()`
stopped traversal even with `CATCH_GET_CHILD`. Six cases exited 255 at runtime.

- `bug52238` throws while obtaining the iterator for `iterator_to_array()`.
- `bug69737` calls an undefined parent method during heap comparison.
- The four `recursiveIteratorIterator_*_error` tests throw from
  `beginChildren()`, `callHasChildren()`, `endChildren()` or `nextElement()`.
  Each exercises traversal with and without `CATCH_GET_CHILD`.

## Frozen SDK result

On 2026-12-19, the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK on macOS 27.2.1 arm64.
The compiler revision was `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
The SDK supplied stock PHP 8.4.29 NTS and all candidate modes.

Every whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
matched before and after the run. The commands below include these checks
and the SDK metadata fingerprint. The raw report stays private.

This is local parity evidence. Registration and Linux validation follow
independent review. The [published census](../../census/README.md#twenty-six-report-snapshot)
is unchanged. The 20% target requires 4,344 distinct strict matches out of
21,720. This run measures neither native dispatch nor memory safety.

## Selection and manual review

I froze the [manifest](php-8.4.29.sha256) before running any cases. The
[release inventory](../../census/README.md#verify-the-inventory) contains
783 paths under `ext/spl/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`).

1. Remove all paths claimed by the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   [Upstream](../../upstream/php-8.4.29.sha256) and [stdlib](../../stdlib/upstream.sha256)
   claim two and eight, with two in common. [SPL collections](../spl-collections/php-8.4.29.sha256)
   and [SPL interfaces](../spl-interfaces/php-8.4.29.sha256) add 150 and 120.
   That leaves 505. No other shard claimed a selected path at review time.
2. On the relative name below that directory without `.phpt`, reject 177
   matches of `directoryiterator|filesystemiterator|fileobject|fileinfo|globiterator|^dit_|^observer_|^class_|^spl_autoload`.
   All search expressions here use case-insensitive Python regexes.
3. Set aside 62 files without exactly `TEST`, `FILE`, then `EXPECT` or
   `EXPECTF` in that order. Reject 93 further cases matching
   `file|\bdir\b|directory|glob|autoload|include|require|stream|fopen|\bchdir|\bmkdir|\bunlink|__DIR__|php://|\b(?:un)?serialize\s*\(`
   anywhere in the raw `FILE` body, including comments. This conservative
   filter can exclude harmless text. All 173 remaining bodies match
   `iterator|arrayobject|spl|countable|exception`.
4. Order by `FILE` byte length (after the header newline up to the next
   header), then by path. Leave seven over 2,073 bytes for later. Before
   manual review, set aside six by title for fiber destruction, crashes or
   reentrant mutation risk. These are `gh24264_5`, `bug81992b`, `bug73423`,
   `recursiveiteratoriterator_next_during_endchildren`,
   `recursiveiteratoriterator_next_during_valid` and
   `recursiveiteratoriterator_rewind_during_next`.

I inspected the sole executable section and dependencies of each of the
160 candidates. I deferred these 18 before execution and kept all others
in inventory order. Names omit the `.phpt` suffix.

| Reason | Cases |
| --- | --- |
| 200,000 iterations or an extreme resize | `bug71153`, `bug67247` |
| Random API, including a fixed-range call | `heap_003`, `heap_005`, `heap_006`, `gh18018` |
| Object identity probe, reference counts or cyclic garbage collection | `spl_object_id`, `gh8044`, `fixedarray_023`, `SplObjectStorage/bug53071`, `bug65387` |
| Targets a missing reference, double free, use after free or debug handler lifetime | `bug78436`, `bug71735`, `bug67538`, `bug79151`, `gh21499`, `gh18322` |
| Calls `next()` from `valid()` during recursive iteration | `iterator_021` |

The 93 `EXPECT` and 49 `EXPECTF` cases use in-memory values, local classes
and SDK built-ins including SPL, Reflection and PCRE. There are no external
fixtures, filesystem or directory operations, subprocesses or network calls.
`serialize_property_tables` inspects arrays returned by `__serialize()`
directly. It decodes no payload. Both `InfiniteIterator` tests stop through
a counter and break (`iterator_008`) or an outer limit (`iterator_011`).
In `bug42703`, `valid()` always returns true but `current()` throws immediately.

The cases exercise filter callbacks, cache invalidation on rewind, seeks
after detaching objects, and exceptions during iteration and destruction.
They also cover recovery after a comparison throws in a heap or priority
queue, and how property hooks and magic methods interact with ArrayObject.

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
scratch=$(mktemp -d /private/tmp/spl-iterators.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/spl-iterators/php-8.4.29.sha256
report="${PRIVATE:?}/spl-iterators.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
d528db455c38b2417c738b6ed928685b21e37e745b9644f1a6c5c53a6d0fbaf5  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for selection in compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
                 compatibility/shards/*/php-8.4.29.sha256; do
    if [ "$selection" != "$manifest" ]; then
        awk '{print $2}' "$selection"
    fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 142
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
