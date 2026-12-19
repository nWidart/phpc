# Compile-only PHP diagnostics

All six [Zend calls cases rejected before execution](../zend-calls/README.md#six-failures-before-target-execution)
produced the exact stock PHP fatal diagnostic in `phpc run`, `phpc pack`
and `phpc standalone --embedded`. Each command exited 255 with empty stderr.
Neither packaging command left a bundle or executable at its destination.

The SDK's `php -n -l` also rejected each program with exit 255. Its stdout
was the stock diagnostic followed by `Errors parsing <absolute filename>`
and a newline. This establishes that compilation alone exposed each error.
The table gives the actual lines used by the [probe](probe.py). PHP's
`EXPECTF` placeholder alone would have accepted a different line.

| PHPT under `Zend/tests/` | Line |
| --- | ---: |
| `arg_unpack/positional_arg_after_unpack_error.phpt` | 3 |
| `named_params/attributes_duplicate_named_param.phpt` | 4 |
| `named_params/attributes_positional_after_named.phpt` | 7 |
| `named_params/positional_after_named.phpt` | 3 |
| `named_params/unpack_and_named_2.phpt` | 3 |
| `variadic/illegal_variadic_override_ref.phpt` | 8 |

## What this establishes

The probe reads the original PHPTs through the [registered pins](../../census/evidence.py),
checks all six file hashes before execution and stages each PHP body in
a private directory. It validates the stock transcript against the upstream
expectation and separately requires exact bytes for the fatal message,
absolute staged filename, line and surrounding newlines. It compares all
three candidate commands directly against that same stock invocation.
It checks both streams in full without path substitution or parsing the
driver's abbreviated failure messages.

A valid control prints a marker and exits 255 at runtime. Stock and
`phpc run` must produce that marker. Both packagers must succeed, and both
outputs must run with the same marker and exit after deleting the source.
This distinguishes a functioning toolchain from an unrelated build failure.

**No new execution credit.** The six failures are observations of compiler
commands. No VM bundle or embedded application for these cases ran. The
[VM diagnostic fallback](../../../src/vm.rs) can obtain the error by
linting the original source after a compilation failure. A matching message
cannot identify which compiler stage initially failed. Attributing the
cause to that stage would require separate internal evidence. To count
negative cases, a future profile would have to declare the required
compile-only outcome and stage for each pinned case before running it.
These six remain `harness_error` in the [strict census](../../census/README.md).

## Reproduce

Measured 19 December 2026 on macOS 27.2.1 arm64 using the original compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and full
`phpc-8.4.29-darwin-aarch64-v2` SDK. The reported SDK fingerprint was
`5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b`.
Keep runs with other fingerprints separate.

Use a trusted local `PHP_SRC` checkout with the `php-8.4.29` tag and Git
support for `--no-lazy-fetch`. Set `PHPC` to the compiler and
`PHPC_EMBED_RUNTIME` to the matching full [SDK](../../../docs/embedded.md).
From the repository root, run offline on macOS with Python 3.9 or later.

~~~sh
set -eu
export PHPC_EMBED_RUNTIME
verify_inputs() {
    shasum -a 256 -c - <<EOF
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
}
verify_inputs
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    python3 -B compatibility/shards/compile-diagnostics/probe.py \
    --php-src "$PHP_SRC" --phpc "$PHPC"
verify_inputs
~~~

Exit 0 prints one JSON document after every check succeeds. Exit 1 means
a control or case failed. Exit 2 indicates incorrect usage or a failed
preflight. Keep failure logs private.

The [synthetic controls](test_probe.py) cover incorrect status, changed
streams, wrong filenames and lines, lint mismatches, failed control builds,
changed inputs and residual files, directories or dangling symlinks.
Run them without an SDK or php-src checkout.

~~~sh
python3 -B compatibility/shards/compile-diagnostics/test_probe.py -v
~~~
