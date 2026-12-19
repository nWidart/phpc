# PHP 8.4.29 lazy objects

**All 142 additional tests passed strictly.** Stock PHP met every PHPT
expectation. For each file, `phpc run`, relocatable VM and linked embedded
execution matched stock on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The offline driver
exited 0 with no failures, skips, unsupported cases, timeouts, pack
rejections or expectation-only matches.

Stock exited 0 in 141 cases. In `init_exception_001.phpt`, a dynamic write
on the second ghost triggers an uncaught initializer exception. All four
executions produced the fatal diagnostic and exited 255. Two passing tests
also check warnings. `fetch_magic_prop_recursive_may_initialize.phpt`
reads an undefined property through a recursive getter.
`init_exception_reverts_initializer_changes_props_ht_ref.phpt` reads an
undefined local variable after the initializer writes a global.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran on macOS 27.2.1 arm64
with compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
The full `phpc-8.4.29-darwin-aarch64-v2` SDK supplied stock PHP and
the runtime for all three candidate modes. The commands below pin the
compiler, SDK archive, SDK metadata and selection by SHA-256.

Each whole-file hash matched the tagged blob, inventory, checkout and
report row. The compiler, SDK archive, selection and checkout hashes
were unchanged after execution. The raw report stays private.

These local results measure observable behavior. They do not establish
native dispatch or memory safety. Independent review, registration and
Linux validation remain separate. The [26-report census](../../census/README.md#twenty-six-report-snapshot)
is unchanged. The 20% target requires 4,344 strict matches out of 21,720.

## Selection and manual review

The [release inventory](../../census/README.md#verify-the-inventory) contains
229 PHPTs under `Zend/tests/lazy_objects/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). I kept inventory order
and froze the [manifest](php-8.4.29.sha256) before running any case.

1. Leave the 12 nested `rfc/` examples out of scope. Of 217 direct children,
   [upstream](../../upstream/php-8.4.29.sha256) owns `get_properties.phpt`
   and [Zend objects](../zend-objects/php-8.4.29.sha256) owns nine other
   paths. The other 24 registered selections and the other local worktree
   manifests added no claims here.
2. From 207 remaining files, set aside the following 62 by basename before
   manual review. These groups can be reviewed separately.
3. I read the executable sections and checked dependencies of the remaining
   145. I deferred `init_fatal.phpt` because it evaluates malformed PHP.
   Both `initializer_must_return_the_right_type.phpt` and `isLazy.phpt`
   construct current-time DateTime objects, so I excluded them even though
   their output need not display the time. I kept all other 142 cases.

| Outside the review | Count | Reason |
| --- | ---: | --- |
| `gh*`, `oss_fuzz_*` | 39 + 4 | Leave issue and fuzz reproducers for targeted safety review. |
| `gc_*`, `unclean_shutdown.phpt` | 6 + 1 | Collection and shutdown behavior need separate scrutiny. |
| `jit_*` | 8 | This comparison does not establish JIT coverage. |
| `init_trigger_debug_zval_dump.phpt` | 1 | Reference counts can depend on the execution mode. |
| `use_case_*` | 3 | Leave application examples with the separate RFC review. |

Every pin contains only `TEST`, `FILE` and either `EXPECT` (32) or
`EXPECTF` (110). No setup, cleanup, INI override, external fixture,
subprocess, network or filesystem access is needed. The SDK supplies
Reflection, JSON, date and standard functions. The internal-class tests
reflect DateTime and a subclass to exercise rejection. Serialization
round trips use only values produced by the same test.

The cases cover ghost and proxy initialization through property hooks,
references, iteration and cloning. They also check what survives a thrown
initializer, when raw writes bypass hooks, and whether reset calls or skips
destructors. Read upstream labels with care. In `skipLazyInitialization.phpt`
both factories create ghosts. In `write_initializer_exception.phpt` the
proxy run also prints the ghost label. Each file counts once.

## Reproduce offline

Run in Bash from the repository root on macOS with Python 3.9+, Git
supporting `--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute
paths for `PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private
directory outside the repository). Verify compiler provenance before
setting the revision. Review all sections again before changing any pins.
Keep raw reports private.

~~~sh
set -euC -o pipefail
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/lazy-objects.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/lazy-objects/php-8.4.29.sha256
report="${PRIVATE:?}/lazy-objects.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
ebe84fb83a41ee33c26aed093893facac282e1d06cd372dcd758b76470244357  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/*/php-8.4.29.sha256 > "$scratch/claims"
awk 'NR==FNR {count[$0]++; next} count[$2]!=1 {exit 1}' "$scratch/claims" "$scratch/pins"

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
