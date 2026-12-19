# Reviewed PHP 8.4.29 CLI tests

[The manifest](php-8.4.29.sha256) pins 90 upstream PHPTs by SHA-256 and
relative path. The files come from php-src tag `php-8.4.29`, commit
`7d70f887545452179c543abf44c97d643498f62d`. This selection is separate
from the [bundled fixtures](../README.md).

- 55 Zend tests cover references and unpacking, named and variadic calls,
  closures, attributes, enums, typed and hooked properties, asymmetric
  visibility, lazy objects, generators, fibers, exception handling and more.
- 8 tests under `tests/` exercise classes, cloning, branching, function calls,
  assignment order and string indexing.
- 27 extension tests cover standard arrays, math and binary strings, ctype,
  date, filter, hash, JSON, mbstring, PCRE, reflection, SimpleXML, SPL and
  tokenizer.

The selection targets small, self-contained programs that can compile and
run under the embedded profile, including warning and runtime error paths.
Review covered the complete PHPTs, including two 64-bit SKIPIF checks and
settings for assertions, garbage collection, exception traces and error
reporting. No selected test needs external fixtures, CLEAN,
network access, subprocesses or filesystem writes. Review every section
again before changing a pin. Only run against a trusted, stable checkout.
The driver executes PHP as your user without sandboxing.

For an isolated run on the trusted main branch, use the
[manual Linux x86-64 check](https://nwidart.github.io/phpc/guides/executable/#manual-linux-x86-64-check).
It selects the SDK baseline and automatic extensions. The separate [arm64 CI census](../ci/README.md#reproduce-the-release-census)
runs the registered selections on a fresh public checkout with the full SDK.

## Reproduce

From the repository root on macOS or Linux, use Python 3.9+, a release build
of phpc and the [prebuilt embedded toolchain](https://nwidart.github.io/phpc/guides/executable/).
Put PHP 8.4.29 NTS and its matching php-config on PATH. Set the two paths
below to the local checkout and installation.

~~~sh
export PHP_SRC=/path/to/php-src-8.4.29
export PHPC_EMBED_RUNTIME=/path/to/embedded/install
python3 -B compatibility/upstream/run.py --php-src "$PHP_SRC" --jobs 2 \
  --phpc target/release/phpc --json > upstream.json
~~~

Use `--baseline sdk` for the SDK CLI as the reference or leave the default
`--baseline host` for PHP on PATH. Record [compiler provenance](../README.md#runtime-identity-and-sharing-results)
before running. Add `--auto-extensions` to select a registry for each test,
including its declared EXTENSIONS. Omit `--json` and the redirection for
per-test progress. The wrapper checks
all hashes and the selection size before starting [phpt.py](../phpt.py)
with `--embedded`, a 30-second timeout per process and one or two workers
(default two). It does not fetch files, build PHP or discover extra tests.

Stock `php -n` must satisfy each PHPT expectation. The driver compares
exit status, stdout and stderr independently for `phpc run`, relocatable
VM and linked embedded execution, with the [driver's virtual path
translation](../README.md#reading-results). Each file counts once in
`selected = PASS + FAIL + SKIP + UNSUPPORTED`. Mode totals count only
cases reaching those comparisons. Check the summary even on exit 0,
which permits skips and unsupported cases. Exit 1 means failures or no
passes. Exit 2 indicates a preflight or argument error.

## Checking a report

To confirm that a JSON report covers exactly these files and that every
case passed all three modes, run this from the same directory as above.

~~~sh
python3 - <<'PY'
import json
from pathlib import Path

manifest = Path("compatibility/upstream/php-8.4.29.sha256")
pins = {name: digest for digest, name in
        (line.split("  ", 1) for line in manifest.read_text().splitlines())}
report = json.loads(Path("upstream.json").read_text())
rows = report["results"]
print(report["summary"], report["modes"])
for row in rows:
    if row["status"] != "PASS":
        print(row["test"], row["status"], row.get("reason", ""))
assert report["version"] == "8.4.29" and not report["local"]
assert len(rows) == len(pins) == report["summary"]["selected"] == 90
assert {row["test"]: row["sha256"] for row in rows} == pins
assert all(row.get(key) == "PASS" for row in rows
           for key in ("status", "run", "vm", "embedded"))
PY
~~~

## Results for the 90-case selection

On macOS arm64 with PHP 8.4.29 and the v2 SDK, all 90 pinned cases passed
with the full extension registry and again with `--auto-extensions`. Each
case matched stock PHP in the original-file runner, explicit VM and linked
executable. All hashes matched the manifest. Neither run had skips,
unsupported cases or failures. The six additions exercise numeric PHP
settings that previously prevented the embedded driver from running them.

## Earlier automatic selection results

With `--auto-extensions` and the v2 SDK, macOS arm64 and Debian 12 arm64
each passed the original 84 cases in all three modes using PHP 8.4.29. No tests
were skipped or unsupported. The reports matched all 84 manifest hashes.
This sample checks selected observable behavior. It does not measure the
fraction of the PHP language or standard library supported.

## Earlier fixed-profile reference result

On macOS 27.2.1 arm64, PHP 8.4.29 NTS and phpc built with
`cargo build --offline --locked --release` from `234cee0`, the two-worker
run selected **84** files. **84 passed, 0 failed, 0 skipped, 0 unsupported.**
All 84 reached and passed each of run, VM and embedded. The stock CLI
exited 255 for `Zend/tests/add_002.phpt` (expected uncaught TypeError)
and 0 for the other 83. There were no pack rejections or timeouts.

All test hashes matched the release's Git blobs. A first run used shared
build artifacts that changed during execution. The reference run repeated
the entire selection with a private compiler build and a fixed copy of the
supplied runtime. Both runs produced identical per-test records.

| Reference artifact | SHA-256 |
| --- | --- |
| phpc | `f3bcc68eb0f25aaa199839ef8c4ca1486bd716f45d31d3f0548571c4703b4b92` |
| libphpc.a | `542122347a2dc208b90faa584a719b4fec79831717ce04d9d12af2b2bdec1783` |

These results describe the reviewed subset only. A pass establishes
observable behavior for the case and makes no claim about native dispatch.
