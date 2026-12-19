# PHP 8.4.29 in-memory SQLite

**All 74 tests matched stock PHP 8.4.29 NTS in all three modes.**
Stock met every PHPT expectation. For each case, `phpc run`, relocatable VM
and linked embedded execution matched its exit status, stdout and stderr
under the [driver's path rules](../../README.md#reading-results).
The offline driver exited 0 with no failures, skips, unsupported cases,
timeouts, pack diagnostics or expectation-only matches.

Stock exited 0 in 73 cases. In `bug_47769.phpt`, the PDO subclass calls
its protected method successfully inside `quote()`. Calling that method
from global scope then raises an uncaught error. All modes reproduced
the diagnostic and exit 255.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK on macOS 27.2.1 arm64.
The compiler revision was `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
The commands below record the manifest, compiler, archive and SDK metadata
hashes. Each whole-file SHA-256 matched the tagged blob, inventory,
checkout and report row. The pins, checkout files, compiler and SDK archive
were unchanged after execution.

These are local results for the selected programs. They do not measure
native dispatch or memory leaks. Registration and Linux validation await
independent review. The published census is unchanged.

## Selection and manual review

I froze the [74 whole-file pins](php-8.4.29.sha256) before execution.
The [release inventory](../../census/README.md#verify-the-inventory) at
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`)
contains 188 PHPTs recursively under `ext/pdo_sqlite/tests/` and
`ext/sqlite3/tests/`. No path overlapped the [26 registered selections](../../census/README.md#twenty-six-report-snapshot)
or other available compatibility manifests.

1. In inventory order, keep the 117 files containing the literal bytes
   `:memory:`. The other 71 include tests that open a database through
   `new_db.inc`. Even that in-memory helper requires a filesystem read.
2. Defer the 21 with any `SKIPIF`, `INI`, `CLEAN` or `REDIRECTTEST` section.
   These include platform and SQLite build gates, resource-heavy inputs,
   extension loading, file-backed databases and a redirect to the PDO suite.
3. Defer the following 22 after inspecting the programs. Names are relative
   to each extension's tests directory and omit `.phpt`. Keep all others.

| Extension | Reason | Files |
| --- | --- | --- |
| PDO SQLite | Persistent connection state or library version | `bug43831`, `gh23962`, `pdo_sqlite_get_attribute` |
| PDO SQLite | Custom stream wrapper or external stream helper and clock | `bug70862`, `subclasses/pdosqlite_004_blobopen` |
| PDO SQLite | Requires PDO PostgreSQL | `subclasses/gh_16131`, `subclasses/pdosqlite_005` |
| PDO SQLite | Reentrant statement operations, shutdown during collation or buffer lifetime during fetch | `gh23756`, `gh23756_2`, `gh23756_3`, `gh23756_4`, `gh23756_5`, `gh25588`, `pdo_sqlite_reentrant_bind` |
| SQLite3 | Includes the database helper | `sqlite3_38_backup` |
| SQLite3 | Access after close or closing with a live blob or callback | `bug66550`, `bug69972`, `sqlite3_close_blob_stream`, `sqlite3_close_from_callback`, `sqlite3_close_from_callback_aggregate`, `sqlite3_close_from_callback_authorizer`, `sqlite3_close_from_callback_collation` |

I read every selected program and checked its dependencies. Each has one
`FILE` section, `TEST`, `EXTENSIONS` (47 PDO SQLite and 27 SQLite3), and
either `EXPECT` (64) or `EXPECTF` (10). Ten also have `CREDITS`. All use
the SDK's built-in modules and literal in-memory databases. No program
requires external data, plugins, temporary files, filesystem access or
networking. The driver uses private scratch space for compilation.

The cases cover lazy and associative fetches, duplicate column names,
statement reuse after errors, parameter type changes, integer limits,
rollback, callbacks and query authorization. Deferrals are outside the
run and do not count as skips.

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
scratch=$(mktemp -d /private/tmp/sqlite-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/sqlite-values/php-8.4.29.sha256
report="${PRIVATE:?}/sqlite-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
0ebf544b240ea8281ff91ef0629dc50910d6361d017f224478acb6e02fdc1fe6  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/pins" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS

names = [line.split()[1] for line in Path(sys.argv[1]).read_text().splitlines()]
claimed = {line.split()[1] for selection in SELECTIONS.values()
           if selection.manifest.resolve() != Path("compatibility/shards/sqlite-values/php-8.4.29.sha256").resolve()
           for line in selection.manifest.read_text().splitlines()}
if len(set(names)) != len(names) or claimed.intersection(names):
    sys.exit("Duplicate or registered path")
PY

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 74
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
