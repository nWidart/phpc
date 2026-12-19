# PHP 8.4.29 class behavior

**119 of 148 tests matched stock in all three modes.** Stock PHP met all
148 upstream expectations. `phpc run` matched every stock exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The relocatable VM and linked embedded program each executed and matched
the same 119 cases, including all 82 stock exits of 0 and 37 of 66 exits
of 255. The driver exited 1 with 29 failures and no skips, unsupported
tests, timeouts or expectation-only matches.

## Failures before execution

For all 29 failures, stock exited 255 and packing returned the same exit
status and diagnostic without producing a VM bundle. Embedded linking
also exited 255. The recorded link and pack diagnostics agree, with empty
stderr. Neither packaged mode executed these programs, so all 29 remain
strict failures. The table omits `.phpt`.

| Cases | Count | Fatal diagnostic |
| --- | ---: | --- |
| `__call_002`, `__set__get_002`, `__set__get_003` | 3 | Invalid magic method parameter count |
| `bug29446` | 1 | Duplicate class constant |
| `property_override_*` with a public or protected parent and a change between static and instance storage | 12 | Cannot redeclare the property with different storage |
| `property_override_*` with unchanged storage and narrower visibility than the parent | 6 | Child access must allow at least the parent's visibility |
| `static_mix_1`, `static_mix_2` | 2 | Change between static and instance methods |
| `static_this`, `this` | 2 | Invalid parameter or assignment to `$this` |
| `type_hinting_005a`, `type_hinting_005c`, `type_hinting_005d` | 3 | Incompatible method declaration |

The other 18 property overrides passed, including every private parent
case. Runtime access errors such as calling a private method from a
subclass in `private_003b` also passed in all modes.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran on macOS 27.2.1 arm64
with compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Stock PHP
8.4.29 and the candidates used the full `phpc-8.4.29-darwin-aarch64-v2`
SDK. The reproduction checks below pin the manifest, compiler, archive
and SDK metadata. Whole-file SHA-256 values agreed across the tagged
blobs, census inventory, checkout and validated report. Input hashes
were unchanged after execution.

This local run measures only these paths. It does not establish native
dispatch or change the published census. The 20% target requires 4,344
strict matches among 21,720 release paths. Registration and Linux
verification await independent review.

## Selection and manual review

The PHP 8.4.29 [inventory](../../census/README.md#verify-the-inventory)
contains 283 paths under `tests/classes/` at php-src commit
`7d70f887545452179c543abf44c97d643498f62d`. I excluded the union of the
[26 registered selections](../../census/README.md#twenty-six-report-snapshot).
[Upstream](../../upstream/php-8.4.29.sha256) claims two paths and
[language-classes](../language-classes/php-8.4.29.sha256) claims 113 others.
No other claim overlapped the selection.

Of the remaining 168, I limited manual review to whole files of at most
2,200 bytes. This left nine larger tests outside review. I read the 159
candidates' executable sections, including six `SKIPIF` checks, and traced
the included files. I deferred these 11 cases before freezing the
[148 pins](php-8.4.29.sha256) in inventory order. Names omit `.phpt`.

| Cases | Reason |
| --- | --- |
| `autoload_001` through `autoload_006` | Load separate class or interface definitions from the root, derived, implements and interface autoload fixtures. |
| `constants_basic_003`, `interface_optional_arg_003` | Include a sibling `.inc` defining a constant's class or an interface. |
| `bug65768`, `constants_comments_001` | The embedded profile excludes `date.timezone` and `opcache.save_comments`, respectively. |
| `autoload_019` | Recursive lookup of the same name with different capitalization relies entirely on the engine's reentry guard. |

Every pin contains `TEST` and `FILE`, with 68 `EXPECT` and 80 `EXPECTF`.
The only additional section sets `error_reporting=4095` in
`array_access_003`. The tests use fixed data and SDK facilities including
SPL and Reflection. Selected autoloaders never open files. The recursion
in `autoload_018` stops after 12 calls, and `autoload_021` uses a path-like
string solely as an invalid class name. Serialization uses local values
or a fixed empty object literal. No test needs external fixtures, network
access or subprocesses.

Coverage includes all 36 parent and child combinations of property visibility
and static or instance storage. The method cases distinguish a parent's
private implementation from a child's same-named method and exercise
`__call` through scope resolution and callbacks. Other cases cover cloning,
destructor visibility at shutdown, indirect writes through `ArrayAccess`,
iterator exceptions and argument compatibility in overrides.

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
scratch=$(mktemp -d /private/tmp/class-semantics.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/class-semantics/php-8.4.29.sha256
report="${PRIVATE:?}/class-semantics.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
b76132f6f4ef3f616a413a1f9a1b07ab14aebae96d1a03bb1aada67318fc5e1a  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" | cmp - compatibility/census/php-8.4.29.shards
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 > "$scratch/claimed"
for pins in compatibility/shards/*/php-8.4.29.sha256; do
    if [ "$pins" != "$manifest" ]; then
        awk '{print $2}' "$pins" >> "$scratch/claimed"
    fi
done
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 148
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
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"], row.get("pack_diagnostic"))
PY
~~~

Check the counts even on exit 0, which permits skips and unsupported cases.
Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
