# Compile-only PHP diagnostics

All 26 [object rejections](../zend-objects/README.md#compile-rejections) and
all six [call rejections](../zend-calls/README.md#six-failures-before-target-execution)
reproduced the stock PHP diagnostic byte for byte in `phpc run`, `phpc pack`
and `phpc standalone --embedded`. Stock and all three commands exited 255
with empty stderr. Neither packaging command left anything at its destination.

| Selection | Fatal errors | Parse errors | Rejected builds with output artifacts |
| --- | ---: | ---: | ---: |
| Zend objects | 25 | 1 | 0 |
| Zend calls | 6 | 0 | 0 |

The SDK's `php -n -l` also rejected each program with exit 255. Its stdout
was the stock diagnostic followed by `Errors parsing <absolute filename>`
and a newline. This establishes that compilation alone exposed each error.
The [probe](probe.py) fixes the source line for each case. Six typed property
tests specify literal lines in `EXPECTF`. The others use `%d`, which would
accept a different line.

## Object diagnostics

The only parse error was `type_declarations/typed_properties_025.phpt` on
line 4. All other cases below produced fatal errors. Append each suffix
and then `.phpt` to the prefix under `Zend/tests/`.

| Path prefix | Suffixes | Line |
| --- | --- | ---: |
| `ctor_promotion_` | `free_function` | 3 |
| `ctor_promotion_` | `abstract`, `additional_modifiers`, `callable_type`, `interface`, `not_a_ctor`, `null_default`, `variadic` | 4 |
| `ctor_promotion_` | `repeated_prop` | 6 |
| `property_hooks/` | `backed_invariant`, `get_by_ref_backed` | 7 |
| `property_hooks/` | `set_by_ref`, `set_variadic` | 5 |
| `property_hooks/set_value_parameter_type_variance_` | `001`, `002`, `005` | 5 |
| `readonly_classes/` | `readonly_class_property3` | 5 |
| `readonly_props/` | `promotion_error1` | 4 |
| `type_declarations/typed_properties_` | `006`, `008` | 6 |
| `type_declarations/typed_properties_` | `007` | 9 |
| `type_declarations/typed_properties_` | `013`, `014`, `015`, `017` | 3 |
| `type_declarations/typed_properties_` | `025` | 4 |

The other 74 object cases remain outside this probe. In the original object
run, 11 of those programs reached both targets and exited 255. Setter
variance cases `003` and `007` are two examples.

## Call diagnostics

All six calls produced fatal errors.

| PHPT under `Zend/tests/` | Line |
| --- | ---: |
| `arg_unpack/positional_arg_after_unpack_error.phpt` | 3 |
| `named_params/attributes_duplicate_named_param.phpt` | 4 |
| `named_params/attributes_positional_after_named.phpt` | 7 |
| `named_params/positional_after_named.phpt` | 3 |
| `named_params/unpack_and_named_2.phpt` | 3 |
| `variadic/illegal_variadic_override_ref.phpt` | 8 |

## What this establishes

The probe checks the [registered manifests](../../census/evidence.py) for
[Zend calls](../zend-calls/php-8.4.29.sha256) and
[Zend objects](../zend-objects/php-8.4.29.sha256) against the frozen
PHP 8.4.29 inventory. It verifies all 32 selected PHPT
hashes before execution. Each case uses one absolute path to the same
staged PHP body in a private directory across all five commands. The probe
validates the stock transcript against the upstream expectation and
separately requires exact bytes for the error kind, message,
absolute staged filename, line and surrounding newlines. It compares all
three candidate commands directly against that same stock invocation.
It checks both streams in full without path substitution or parsing the
driver's abbreviated failure messages.

A valid control passes lint, prints a marker and exits 255 using a
promoted property. Stock and `phpc run` must produce that marker. Both
packagers must succeed. After the probe deletes the source, both outputs
must run with the same marker and exit status.
This distinguishes a functioning toolchain from an unrelated build failure.

**No new execution credit.** These 32 failures are observations of compiler
commands. No VM bundle or embedded application for these cases ran. The
[VM diagnostic fallback](../../../src/vm.rs) can obtain the error by
linting the original source after a compilation failure. A matching message
cannot identify which compiler stage initially failed. Attributing the
cause to that stage would require separate internal evidence. To count
negative cases, a future profile would have to declare the required
compile-only outcome and stage for each pinned case before running it.
All 32 retain the `harness_error` classification under the
[strict census rules](../../census/README.md#read-the-counts).

## Reproduce

Measured 19 December 2026 on macOS 27.2.1 arm64 using the original compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and full
`phpc-8.4.29-darwin-aarch64-v2` SDK. The reported SDK fingerprint was
`5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b`.
Keep runs with other fingerprints separate.

Use a trusted local `PHP_SRC` checkout with the `php-8.4.29` tag and Git
support for `--no-lazy-fetch`. Set `PHPC` to the compiler and
`PHPC_EMBED_RUNTIME` to the matching full [SDK](https://nwidart.github.io/phpc/guides/executable/).
From the repository root, run offline on macOS with Python 3.9 or later.

~~~sh
set -eu
umask 077
export PHPC_EMBED_RUNTIME
TMPDIR=$(mktemp -d /private/tmp/compile-diagnostics.XXXXXXXX)
export TMPDIR
verify_inputs() {
    shasum -a 256 -c - <<EOF
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
}
verify_inputs
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    python3 -B compatibility/shards/compile-diagnostics/probe.py \
    --php-src "$PHP_SRC" --phpc "$PHPC" > "$TMPDIR/probe.json"
verify_inputs
~~~

Exit 0 writes one JSON document after every check succeeds. The
`diagnostics` array lists each PHPT, error kind, line, exit, comparison
results and artifact count. Exit 1 means a control or case failed.
Exit 2 indicates incorrect usage or a failed preflight. Keep failure logs
private.

The [synthetic controls](test_probe.py) cover incorrect status, changed
streams, wrong error kinds, messages, filenames and lines, lint mismatches,
failed control builds or runs, changed inputs and residual files,
directories or dangling symlinks.
Run them without an SDK or php-src checkout.

~~~sh
python3 -B compatibility/shards/compile-diagnostics/test_probe.py -v
~~~
