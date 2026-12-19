# PHP 8.4.29 Zend bug regressions from 60000

**144 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed 148 tests. Of those, 144
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 16 strict failures. No cases were skipped,
unsupported by the driver or timed out. Four failures matched their
expectations but not the stock transcript.

| Stock exit | Selected | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| 0 | 118 | 117 | 1 | 0 |
| 255 | 42 | 27 | 3 | 12 |

## Diagnostics

For 12 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 12 remain
`FAIL`. The table lists stems under `Zend/tests/`.

| Stock diagnostic | Cases |
| --- | --- |
| Incompatible method declaration (3) | `bug60573`, `bug60573_2`, `bug64988` |
| Access level too strict (3) | `bug61970_1`, `bug61970_2`, `bug62814` |
| Method name must be a string (2) | `bug60611`, `bug60613` |
| Invalid parameter declaration (2) | `bug64515` (redefined parameter), `bug69767` (default type) |
| Cannot unset `$this` (1) | `bug68370` |
| Parse error: memory exhausted (1) | `bug64660` |

Four tests ran in both targets and satisfied their expectations, but their
transcripts differed from stock. All involve the script path inside
printed values:

- `bug60738` and `bug60738_variation` dump a closure. Its `name` holds the
  script path. Stock printed `string(91)` and `string(101)`. Both targets
  printed `string(34)` and `string(44)` for the same rewritten text.
- `bug61767` and `bug64960` print stack traces whose arguments include the
  script path. Stock truncated that argument after 15 bytes. Both targets
  showed a longer prefix of the rewritten path before the ellipsis.

The driver rewrites candidate paths to the stock path before comparing.
These differences are consistent with a shorter runtime path in the
relocated targets. This matches the pattern in the
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
I did not verify the actual runtime paths.

The 27 strict passes with exit 255 covered uncaught exceptions and errors
during execution, trait and interface composition errors, and invalid
callbacks. Examples are `bug60536_002`, `bug62069`, `bug62609`, `bug63173`,
`bug64821.1` through `bug64821.3`, `bug69640` and `bug69788`.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Among the direct PHPT children of `Zend/tests/`, 536 basenames start with
`bug` followed by a numeric ID of at least 60000. The match uses the leading
digits only, so `bug69180-backtrace` and `bug64821.1` count as 69180 and
64821.

The [41 registered selections](../../census/README.md#forty-one-report-snapshot)
claimed one of them, `bug71067.phpt`. I excluded it and kept the other 535
in inventory order. I reviewed them in that order and stopped at the 160th
selected test, `bug69788.phpt`. This covered the first 187 paths. I
deferred the following 27 paths before execution. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `bug60444`, `bug62907`, `bug63305`, `bug65254`, `bug65322`, `bug68148`, `bug69388`, `bug69388_2` |
| Writes, includes or requires additional files | `bug60771`, `bug60825`, `bug60909_1`, `bug63741`, `bug66660` |
| Reads the entry file | `bug61087` |
| Starts a process or shell | `bug60978`, `bug64677` |
| Uses `__halt_compiler()` | `bug60099` |
| SKIPIF depends on a 32-bit build, `dl()` or `USE_ZEND_ALLOC` | `bug62097`, `bug66218`, `bug68412` |
| INI outside the embedded profile: OPcache, `report_memleaks`, `zend.multibyte` or `disable_functions` | `bug63217`, `bug67368`, `bug69092`, `bug69092.2`, `bug69315` |
| Prints the current date | `bug69754` |
| Counts stream resources | `bug68887` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (95 EXPECT and 65 EXPECTF). One also has CREDITS. Eight also
have INI with keys accepted by the embedded runtime profile: `zend.enable_gc=1` for
`bug60139`, `bug63055`, `bug63734`, `bug64896`, `bug69446`, `bug69446_2`
and `bug69534`, and `precision=17` for `bug68797`.

The programs use fixed inputs and SDK built-ins, including SPL, Reflection
and `parse_ini_string()`. The largest loops create 87,380 objects
(`bug63635`) or fill 65,472 arguments (`bug61273`). `bug63882_2` serializes
`$GLOBALS` but prints only `DONE`. No selected test needs external files,
processes or network access.

The cases cover inheritance and trait composition, magic methods,
callbacks, error and exception handlers, shutdown order, references,
generators, `finally`, cycle collection and class constant resolution.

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
scratch=$(mktemp -d /private/tmp/zend-bugs-high.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-bugs-high/php-8.4.29.sha256
report="${PRIVATE:?}/zend-bugs-high.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
a06c02a6c51b09f08017eaadbcf85242055b59ae82f4beec1e45ac5ad32464ce  $manifest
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
