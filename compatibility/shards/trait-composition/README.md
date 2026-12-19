# PHP 8.4.29 trait composition and overrides

**137 of 151 tests passed strictly.** Stock PHP met all 151 expectations
and `phpc run` matched all 151. The relocatable VM and linked embedded
executable each ran 137 tests and matched stock on exit status, stdout
and stderr under the [driver's path rules](../../README.md#reading-results).
The other 14 failed before execution in both modes. The driver exited 1.
There were no skips, unsupported cases, timeouts or expectation-only matches.

| Directory under `Zend/tests/` | Selected | Passed with exit 0 | Passed with exit 255 | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| `traits/` | 122 | 62 | 54 | 6 |
| `attributes/override/` | 29 | 15 | 6 | 8 |
| Total | 151 | 77 | 60 | 14 |

## Diagnostics

Stock exited 255 on 74 tests. On 14 of these, `phpc pack` matched stock's
exit 255, diagnostic on stdout and empty stderr without producing a bundle.
The embedded build also exited 255 with the same recorded diagnostic and
empty stderr. The [verdict rules](../../verdicts.py) reserve
`EXPECTED_REJECTION` for VM-only failures. All 14 remain `FAIL`.

| Path under `Zend/tests/` (omit `.phpt`) | Diagnostic |
| --- | --- |
| `attributes/override/` numbers `003`, `004`, `005`, `006`, `010`, `011`, `021`, `022` | No matching parent method for the override, including private parent methods and a concrete constructor. |
| `traits/bug55524`, `traits/bugs/interfaces` | Parse error on `extends` or `implements` in a trait declaration. |
| `traits/bug60145`, `traits/error_009` | An interface uses a trait or a class extends one. |
| `traits/error_013`, `traits/language018` | A trait alias uses the invalid modifier `static` or `abstract`. |

For comparison, `attributes/override/008.phpt` applies a trait with an
unmatched override to a class. Both targets executed it and reported the
expected fatal error. In `009.phpt` the interface supplies the contract and
the class loads successfully.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry for stock and all three modes.
The commands below include the SHA-256 values for the manifest, compiler,
SDK archive and report's SDK metadata. The manifest, checkout files,
compiler and archive verified before and after the run. Every whole-file
hash matched the tagged blob, inventory and corresponding report row.

This measures local agreement on the selected cases. It does not establish
native dispatch or change the published census. Registration and Linux
verification await independent review. The 20% target remains 4,344
strict matches out of 21,720 paths.

## Selection and manual review

I froze the [manifest](php-8.4.29.sha256) before running the driver. To
reconstruct it from the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`):

1. Take all 165 PHPTs under `Zend/tests/traits/` (including subdirectories)
   and 30 under `Zend/tests/attributes/override/` in inventory order.
2. Exclude the union of the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   Only [upstream](../../upstream/php-8.4.29.sha256) overlaps, with
   `traits/conflict002.phpt` and `traits/inheritance001.phpt`. I found
   no additional claims in the other worktrees' shard manifests.
3. Review the 160 smallest remaining files by whole-file byte count.
   The largest reviewed file is 584 bytes and the smallest of the 33
   outside the review is 591 bytes. There is no tie at the cutoff.
4. Defer the nine cases below. Keep the remaining 122 trait and 29
   override paths in inventory order.

I inspected every executable section and the one referenced include.
All deferrals are under `Zend/tests/traits/` and precede execution.

| Files | Reason for deferral |
| --- | --- |
| `bug55372.phpt`, `bug60369.phpt` | Historical memory corruption and crash reproducers. |
| `bug69579.phpt` | Internal trait double-free regression requiring `zend_test`. |
| `bug74922b.phpt` | Requires a separate `bug74922b.inc` defining a namespaced constant and trait. |
| `constant_016.phpt` | Requires an environment flag and changes `variables_order` to populate `$_ENV`. |
| `get_declared_traits_001.phpt` through `004.phpt` | Enumerate process-wide traits or classes, including a filtered alias list in the last case. |

Each pin has one `TEST`, one `FILE` and either `EXPECT` (71) or `EXPECTF`
(80). Six have `CREDITS`. No other sections remain. The tests use fixed
inputs and built-in facilities, including Reflection and SPL. The autoloader
in `abstract_method_9.phpt` declares three types inline. The two
`bug76773` cases follow a single parent link. No selected program needs
external fixtures, filesystem access, subprocesses or networking.

The cases exercise precedence with `insteadof`, aliases with `as`,
visibility and finality, abstract method compatibility, nested traits,
property and constant conflicts, and static storage across consuming
classes. The override tests distinguish private and protected parent
methods, concrete and abstract constructors, and traits used with and
without an interface contract.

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
scratch=$(mktemp -d /private/tmp/trait-composition.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/trait-composition/php-8.4.29.sha256
report="${PRIVATE:?}/trait-composition.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
310c07817e9ccb70fda525d078007d8e91ab18191d61b8c02f8376f81aa53def  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
git grep -h -E '^[0-9a-f]{64}  ' 99c3317fda68fa2eea4f5b5f2e7c0a5eda661971 -- \
  compatibility/upstream/php-8.4.29.sha256 compatibility/stdlib/upstream.sha256 \
  'compatibility/shards/*/php-8.4.29.sha256' | awk '{print $2}' > "$scratch/claimed"
test "$(wc -l < "$scratch/claimed")" -eq 3140
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 151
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
