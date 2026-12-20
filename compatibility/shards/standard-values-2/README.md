# PHP 8.4.29 standard values, second batch

**45 of 48 tests matched stock in all three modes.** Stock PHP 8.4.29
executed 46 tests and met all 46 expectations. `phpc run` matched stock
on all 46. The relocatable VM and linked embedded program each matched 45
on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure and two skips. No cases were
unsupported, timed out or rejected. One case counted as an
expectation-only match. Pack diagnostics recorded no matches or
differences. Every executed case exited 0 under stock PHP.

| Directory | Selected | Strict passes |
| --- | ---: | ---: |
| `class_object` | 1 | 1 |
| `math` | 31 | 31 |
| `password` | 3 | 1 |
| `serialize` | 7 | 6 |
| `url` | 5 | 5 |
| `versioning` | 1 | 1 |

## Diagnostics

`serialize/bug81111` passed under stock and `phpc run`. The VM and
embedded program both failed the strict comparison, but each matched the
test's `EXPECTF`. The last call unserializes an anonymous class. The
class name contains the path of the script that declares it, so the
warning reports a payload length that depends on that path. The first
difference is at stdout byte 244. Stock reported `Error at offset 0 of
134 bytes`, and both the VM and embedded program reported `of 55 bytes`.
The driver normalizes paths but not lengths derived from them. Its
diagnostic shows only an excerpt, so this report makes no claim about
the bytes after the first difference.

`password/password_get_info_argon2` and
`password/password_hash_error_argon2` skipped in their `SKIPIF`, because
the SDK's `standard` extension is built without Argon2. The driver
recorded the reasons `skip password_get_info not built with Argon2` and
`skip password_hash not built with Argon2`. No mode executed these tests.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `8dffc4781cc099c198de9b03c49ae21309dc28c6`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job and a 30-second timeout, from 04:03 to 04:05 UTC on
a shared host with a load average near 3. No automatic extensions were
enabled and the sandbox denied network access. Each whole-file SHA-256
matched the tagged blob, inventory, checkout and report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The
raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 134 `standard-values` candidates that remained after the
[first batch](../standard-values/README.md). Its expanded `--list` output
has SHA-256
`ad290bb04be559e638be25b85d6e23e4d7d5a71ec325c01a021c04e15b811f24`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I regenerated the list at `8dffc47` and it matched
byte for byte. The pool has 22 ready, 107 review and 5 blocked paths.
None of its paths appears in another manifest or registered selection.

I fixed the rules and the [manifest](php-8.4.29.sha256) before
measurement, and kept every measured outcome. Static tiers and flags only
guided the review. They are not safety verdicts. I read every section of
the 129 paths outside the `blocked` tier, together with their include
files and `SKIPIF` checks. Names omit the `.phpt` suffix.

| Reason | Deferred |
| --- | ---: |
| Tier `blocked`: `POST` input, `gmp` and `zend_test` extensions, unsupported INI keys | 5 |
| First-batch deferrals kept for their original reasons | 14 |
| Loads a fixture file beside the test | 32 |
| Opens its own script as a resource | 14 |
| Skips on 64-bit hosts | 9 |
| Depends on an environment variable in `SKIPIF` | 4 |
| Hashes or verifies Argon2 with a 64 MiB memory cost | 4 |
| Starts a session, which writes session storage | 2 |
| Prints a memory usage difference | 1 |
| Starts a server process and makes HTTP requests | 1 |
| **Total** | **86** |

- **First batch.** The 14 safety deferrals stay deferred: three list
  built-in classes, interfaces or traits, `php_sapi_name` and
  `phpversion` report the SAPI and build, `bug62836_1`, `bug62836_2` and
  `serialization_objects_005` evaluate PHP source, five rely on heap
  spraying or allocator address reuse, and `serialize_globals_var_refs`
  serializes the global symbol table. The first batch also dropped seven
  programs only because their `FILE` sections exceeded 1,536 bytes. I
  reviewed those on their merits and selected all seven:
  `class_object/is_a`, `math/pow`, `password/password_needs_rehash`,
  `serialize/bug65806`, `serialize/bug78438`, `url/base64_decode_basic_002`
  and `versioning/version_compare`.
- **Fixture files.** 15 `math/*_basic` tests require
  `allowed_rounding_error.inc`, and 9 `url/parse_url_basic_*` tests
  include `urls.inc`. Six `class_object` autoloading tests,
  `serialize/005` and `serialize/bug30234` load classes from `.inc`
  files.
- **Self-reads.** Thirteen `math` variation tests and
  `serialize/serialization_resources_001` call `fopen(__FILE__, "r")`.
- **32-bit only.** `math/bindec_basic`, `bug30695`, `decbin_variation1`,
  `dechex_variation1`, `decoct_variation1`, `hexdec_basic`,
  `octdec_basic`, `pow_basic` and `serialize/serialization_miscTypes_001`
  skip unless `PHP_INT_SIZE` is 4. Their 64-bit counterparts are selected
  where they exist.
- **Environment.** `password/password_hash` and
  `password_removed_salt_option` check `SKIP_SLOW_TESTS`,
  `serialize/max_depth` checks `SKIP_PRELOAD`, and `serialize/gh15169`
  checks `SKIP_ASAN`. `password_hash` also prints a hash with a random
  salt. `gh15169` also sets `zend.max_allowed_stack_size` and recurses
  30,000 levels deep.
- **Argon2 cost.** `password/bug75221`, `password_hash_argon2`,
  `password_needs_rehash_argon2` and `password_verify_argon2` hash or
  verify with a 64 MiB memory cost.
- **Other.** `serialize/bug70219` and `bug70219_1` call `session_start`.
  `serialize/bug81142` prints a `memory_get_usage` difference, which
  depends on the allocator. `url/get_headers_error_003` starts the CLI
  server.

All 48 pins have `TEST`, `FILE` and one expectation (44 `EXPECT` and 4
`EXPECTF`). One adds `DESCRIPTION`. Thirty-four have `SKIPIF`, and 29 of
these require a 64-bit build. The other checks reject Solaris, big-endian hosts, builds
without Argon2 and a predefined `autoload_root` class. Eight set
`precision` or `serialize_precision` in `INI`. `math/bug21523`,
`bug25665` and `bug27646` call `set_time_limit(5)` but print no time.
None needs setup, cleanup, include files, external files, subprocesses or
network access. `serialize/bug81111` passes the script path to the
`SplFileInfo` constructor, which does not open it. `serialize` then
rejects the object. The `url` cases parse literal URLs without
connecting. `password/password_needs_rehash` hashes no password. It
computes one MD5 crypt and one SHA-512 crypt at 5,000 rounds.

The cases cover trigonometric, logarithmic, `fmod`, `hypot`, `pow` and
`number_format` results at 64-bit integer limits, base conversion,
serialization of non-finite floats and float bit patterns, malformed
`SplObjectStorage` and integer payloads, `__sleep` and `__serialize`
round trips, `unserialize_callback_func`, `parse_url` edge cases, base64
decoding, bcrypt rehash checks, `is_a` with autoloading and
`version_compare`.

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
scratch=$(mktemp -d /private/tmp/standard-values-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/standard-values-2/php-8.4.29.sha256
report="${PRIVATE:?}/standard-values-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
2e44906b0a722adbf1ee4e7326a772185b242d9de525ea16450f78fb7a38d9fb  $manifest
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
test "$#" -eq 48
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
if any(row.get("fixtures") for row in rows.values()):
    sys.exit("Unexpected external fixture")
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
