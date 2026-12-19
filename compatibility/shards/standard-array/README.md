# PHP 8.4.29 standard array tests

[The manifest](php-8.4.29.sha256) selects 100 tests under
`ext/standard/tests/array/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
entire PHPT as stored in Git.

The [census](../../census/README.md) contains 852 paths in this directory,
including subdirectories. The [upstream](../../upstream/php-8.4.29.sha256)
and [standard library](../../stdlib/upstream.sha256) selections cover four
and eight respectively, with two in common. This shard excludes all ten.
The other 742 paths remain unmeasured here. This selection is independent
of the census importer's two accepted reports.

## Frozen SDK result

**99 passed, 1 failed, 0 skipped, 0 unsupported.** On 2026-12-19, all
100 stock PHP 8.4.29 tests met their expectations on macOS arm64 (NTS,
full v2 SDK). Stock exited 255 for the uncaught exception in
`bug35821.phpt` and 0 for the other 99. All three candidates reproduced
every exit status. One test differed on stdout in two modes.

| Candidate | Passed | Failed |
| --- | ---: | ---: |
| `phpc run` | 100 | 0 |
| Relocatable VM | 99 | 1 |
| Linked executable | 99 | 1 |

The sole strict failure has verdict `EXPECTATION_MATCH`. There were no
other failures, pack rejections, XFAILs, XPASSes or harness errors.
These results apply to phpc `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`
and SDK `phpc-8.4.29-darwin-aarch64-v2`. Both file hashes matched before
and after execution.

| Artifact | SHA-256 |
| --- | --- |
| phpc | `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437` |
| libphpc.a | `6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692` |

### Minimized difference

In `bug26458.phpt`, stdout first differs at byte offset 107.
`debug_zval_dump` reports reference counts for the array and string on
stock and `run`. VM and embedded print `interned` for both. The binary
key survives and EXPECTF accepts both transcripts. The strict comparison
still fails.

Two independent probes under the same settings isolate the difference
without a binary key or string value. Neither counts toward the 100.

~~~php
<?php
debug_zval_dump([1]);
~~~

The first line is `array(1) packed refcount(2){` on stock and `run`,
and `array(1) packed interned {` on VM and embedded. Changing the probe
to `$a = []; $a[] = 1; debug_zval_dump($a);` produces the same reference
count in all modes. Both probes exit 0 with empty stderr throughout.
This narrows the discrepancy to the observed treatment of a literal.
It does not establish a change to the array's values.

## Review and scope

The selection pairs ordinary calls with regression cases that expose state
through their output.

- Callback tests cover short-circuiting in `array_all`, `array_any`,
  `array_find` and `array_find_key`, callback arity and exceptions.
- Key tests include NUL bytes, negative indices and the next append index
  after deleting a key. Sorts check stability, natural order, mixed keys
  and nested comparisons.
- Reference tests show which arrays change during a walk, what remains
  shared after extraction and how a splice moves the internal pointer.
  Errors include invalid flags, writes through typed references and an
  uncaught exception.

Review covered every section before execution. All 100 have TEST and FILE,
92 have EXPECT and eight have EXPECTF. The only other sections are INI
(`error_reporting=0` in `bug43505.phpt`) and DESCRIPTION (`gh17977.phpt`).
No selected program needs external fixtures, filesystem changes, network
access, subprocesses, SKIPIF or CLEAN. Only the state the tests expose is
compared. For example, `gh17977.phpt` checks the printed results of
`array_any` and `array_all`. This run does not measure memory leaks.

Deferred examples include `locale_sort.phpt` (French locale),
`oom_array_map_zip.phpt` (deliberate memory exhaustion), `gh23111.phpt`
(stack limit and deep recursion) and `bug33989.phpt` (extracts all globals
by reference). Deferred tests are outside the selection and skip counts.

## Reproduce offline

Use Python 3.9+, Git with `--no-lazy-fetch`, a trusted, stable php-src
checkout, a release build of phpc, a C toolchain and the matching
[full v2 embedded SDK](https://nwidart.github.io/phpc/guides/executable/). Export `PHP_SRC`,
`PHPC` (the compiler executable), `PHPC_COMPILER_REVISION` (its verified
full commit), `PHPC_EMBED_RUNTIME` (the SDK installation) and `PRIVATE`
(an existing private directory outside the repository). Keep raw reports
private. The [driver](../../phpt.py) runs PHP as your user without a
sandbox. Review every section again before changing any pin.

From the repository root, verify the selection and working files before
running the driver. This command refuses to overwrite an existing report.

~~~sh
umask 077
python3 -B - "${PHP_SRC:?}" "${PHPC:?}" "${PRIVATE:?}/standard-array.json" <<'PY'
import hashlib
import subprocess
import sys
from pathlib import Path
from compatibility.census.inventory import inventory

root = Path(sys.argv[1]).resolve(strict=True)
pins = inventory(root, "8.4.29")
base = Path("compatibility")
manifest = base / "shards/standard-array/php-8.4.29.sha256"
data = manifest.read_bytes()
if hashlib.sha256(data).hexdigest() != "24bf3246db1bd66da5f1fc6294a5f25c72dfd00a16a9d0f802741736e6f06b9f":
    sys.exit("Selection changed. Review the PHPTs before running.")
names = []
for line in data.decode("ascii").splitlines():
    digest, name = line.split("  ")
    path = root / name
    if (pins.get(name) != digest or path.resolve(strict=True) != path
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
        sys.exit(f"Invalid pin or checkout file: {name}")
    names.append(name)

command = [
    sys.executable, "-B", base / "phpt.py", "--php-src", root,
    "--phpc", sys.argv[2], "--baseline", "sdk", "--embedded",
    "--jobs", "1", "--timeout", "30", "--json", *names,
]
with open(sys.argv[3], "xb") as report:
    result = subprocess.run(command, stdout=report)
sys.exit(result.returncode)
PY
~~~

Stock PHP must satisfy each PHPT expectation. The driver then compares
exit status, stdout and stderr independently for `phpc run`, the relocatable
VM and the linked executable. The [virtual path rule](../../README.md#reading-results)
maps only the virtual root at path boundaries. EXPECTF never relaxes the
candidate comparisons. Inspect `summary`, `verdicts` and `modes` even on
exit zero, which permits skips and unsupported cases.
