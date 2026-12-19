# Literal ownership in PHP 8.4.29

The [standard array shard](../standard-array/README.md#minimized-difference)
still has a strict failure in `ext/standard/tests/array/bug26458.phpt`.
Its first differing stdout byte is at offset 107. The key contains an
actual NUL in both dumps and the same escaped representation in
`var_export`. The difference is visible to PHP programs that capture
`debug_zval_dump` output. The upstream `EXPECTF` accepts both outputs.
This separate diagnostic contributes no cases or passes to the census.

## Frozen result

On 2026-12-19, stock PHP without an ini file, OPcache loaded with CLI
caching disabled, and `phpc run` agreed byte for byte on all seven cases.
The moved virtual VM and embedded CLI both matched stock PHP **with**
OPcache enabled on all seven. This held with shared memory, cold and
warm file-only caches, and cold and warm file-only caches with all
optimizer passes disabled. Each PHP program exited zero with empty
stderr. Only the upstream dump, the literal array and the extracted
string differed from stock. The PHPT driver recorded one strict failure
with verdict `EXPECTATION_MATCH` and no skips or unsupported cases.

| Probe | Stock, disabled, run | Enabled OPcache, moved VM, embedded |
| --- | --- | --- |
| Upstream array and nested value | `refcount(3)`, `refcount(1)` | `interned`, `interned` |
| Literal `[1]` | `packed refcount(2)` | `packed interned` |
| Append 1 to an empty array | `packed refcount(2)` | Same |
| Direct string literal | `interned` | Same |
| Read index 0 from a constant string array | `refcount(2)` | `interned` |
| Build the same string with `.=` | `refcount(2)` | Same |
| Writes, references and two calls | Identical JSON | Same |

The [write probe](writes.php) returns the values after both calls. The
original literal starts fresh each time, including the NUL key. An offset
write and append through an alias leave the original intact. After the
copy separates from its snapshot, their integers differ (9 and 1) while
both see the write through the shared element reference (`Jello world!`).
The standalone string copy keeps its original bytes.

Three sequential HTTP requests to the relocated embedded web executable
returned 200 from one worker PID. Each body exactly matched the stock CLI
bytes. Static history grew from `["start",1]` to `["start",1,2]` inside
each request and reset for the next one. This checks observable state in
one reused worker. It does not measure leaks or establish parity for every
literal or optimizer transformation.

The run used macOS arm64, PHP 8.4.29 NTS, full SDK
`phpc-8.4.29-darwin-aarch64-v2` and release compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. These results describe the
frozen build. SHA-256 values matched before and after the probes.

| Input | SHA-256 |
| --- | --- |
| phpc | `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437` |
| libphpc.a | `6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692` |
| libphpc_server_v1.a | `2bb60c817a2b41bd0e14a6790bbf15da636afabcee2fb71b68389c092d6947f5` |

## Where the ownership changes

1. Stock Zend already interns a direct string operand in
   [zend_insert_literal](https://github.com/php/php-src/blob/php-8.4.29/Zend/zend_compile.c#L570-L579).
   That check looks at the outer zval. It does not recursively intern the
   strings inside a constant array. [phpc run](../../../src/main.rs)
   invokes PHP with `-n` on the source.
2. [The packer](../../../src/vm.c) passes the module to OPcache with
   [file-cache-only settings](../../../src/launch.rs). In PHP,
   [store_script_in_file_cache](https://github.com/php/php-src/blob/php-8.4.29/ext/opcache/ZendAccelerator.c#L1658-L1702)
   calls `zend_accel_script_persist` **before** storing the image.
   [The literal loop](https://github.com/php/php-src/blob/php-8.4.29/ext/opcache/zend_persist.c#L555-L570)
   calls [zend_persist_zval](https://github.com/php/php-src/blob/php-8.4.29/ext/opcache/zend_persist.c#L204-L252).
   This recursively persists array keys and values, marks strings interned,
   and sets the array's GC count to two and its immutable flag. The zvals
   lose their refcounted type flags.
3. [File-cache loading](https://github.com/php/php-src/blob/php-8.4.29/ext/opcache/zend_file_cache.c#L1249-L1271)
   restores pointers without reconstructing the original reference counts.
   The [embedded loader](../../../experiments/embedded/load.inc) supplies
   the image in request memory to the same OPcache code.
   [debug_zval_dump](https://github.com/php/php-src/blob/php-8.4.29/ext/standard/var.c#L352-L382)
   checks `Z_REFCOUNTED_P`. It prints `interned` for both a non-refcounted
   array and a non-refcounted string. For the array, that word describes
   immutable storage. It does not establish that equal arrays were deduplicated.

[Array separation](https://github.com/php/php-src/blob/php-8.4.29/Zend/zend_types.h#L1555-L1563)
duplicates the array on write when its GC count exceeds one.
[Offset assignment](https://github.com/php/php-src/blob/php-8.4.29/Zend/zend_execute.c#L1934-L1952)
copies a string unless it is refcounted with a single owner.
Changing flags in place would expose arena storage to ordinary mutation
and destruction. Rebuilding request-owned literals would require copies,
correct aliasing and lifetimes, and information lost during persistence.
For example, the persisted direct and nested strings no longer tell us
which was refcounted before packing. Neither a loader change nor a
diagnostic rewrite is justified by the dump alone.

## Reproduce

Use Python 3.9+, a C toolchain, a trusted php-src checkout at
`7d70f887545452179c543abf44c97d643498f62d`, a release compiler, the
[full v2 SDK and matching server archive](https://nwidart.github.io/phpc/guides/toolchain/#build-the-web-builder).
Export absolute paths in `PHP_SRC`, `PHPC`, `PHPC_EMBED_RUNTIME` and
`PHPC_SERVER_LIB`. Use a private temporary directory outside the checkout.
The probe executes PHP as your user, links executables and listens on
loopback on an ephemeral port. Keep the output private.

Run from the repository root. Verify the reviewed PHPT digest before
using the standalone driver.

~~~sh
umask 077
TMPDIR=$(mktemp -d) || exit 1
export TMPDIR
case_path=ext/standard/tests/array/bug26458.phpt
digest=ab94fcd3318a98040d829718ceccb4bc223a68d19235c294b0aecff5c045b07f
printf '%s  %s\n' "$digest" "$PHP_SRC/$case_path" | shasum -a 256 -c - || exit 1
python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json \
  "$case_path" > "$TMPDIR/phpt.json"
python3 -B compatibility/shards/literal-ownership/probe.py
~~~

Both commands intentionally report strict differences with exit 1.
Run them separately if the shell stops on error. The first uses the
existing [PHPT driver](../../phpt.py). The [probe](probe.py) verifies the
reviewed PHPT digest, extracts its FILE section in private scratch space
and checks EXPECTF independently of exact stdout comparison. Every CLI
execution must exit zero with empty stderr. The probe prints differing
bytes using Python byte literals. Check its final list of differences
and all three worker responses, since exit 1 alone cannot identify a
new mismatch.

The disabled control loads OPcache with CLI caching off. The shared
control enables it. File-only runs start with a fresh cache, then launch
a second PHP process with timestamp validation off and an exit-88 stub
in place of the staged source. A cache miss fails the probe. Repeat
with a separate cache and `opcache.optimization_level=0`. The probe
restores the original bytes before running phpc, removes the staged
source tree and moves the virtual bundle and linked executables before
launch. No PHP source is needed at the moved location.
