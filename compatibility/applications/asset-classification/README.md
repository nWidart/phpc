# Static assets in strict packages

The [WordPress check](../wordpress/README.md#observed-limits) found five
blocked assets. Four contain bytes that resemble PHP echo tags. One contains
readable PHP in a documentation example. Strict packaging still blocks all
five. This probe changes neither the compiler nor the WordPress test.

## What triggered the audit

On macOS arm64 with phpc `3a4be3c`, Composer 2.10.3 and SDK PHP 8.4.29, the
pinned WordPress 7.1.5 ZIP gave the following results. The original SDK
and the SDK with the [updated loader](https://github.com/nWidart/phpc/pull/135)
gave identical probe results. Offsets count bytes from zero in each
uncompressed file. The [resource check](../../../src/source.php) searches
for `<?php` case-insensitively and `<?=` literally. It does not interpret
JavaScript, validate fonts or require a closing tag.

| File | Audit marker and offset | Interpretation |
| --- | --- | --- |
| `FiraSans-Regular.woff2` | `<?=` at 138817 | Binary font data. With short tags on, PHP first sees `<?` at 64634. |
| `cardo_normal_700.woff2` | `<?=` at 32960 | Binary font data. PHP sees the echo tag first under both settings. |
| `Inter-VariableFont_slnt,wght.ttf` | `<?=` at 134619 | Binary font data. With short tags on, PHP first sees `<?` at 53984. |
| `customize-loader.js` | `<?php` at 728 | A link in a JavaScript comment contains a PHP example calling `wp_customize_url()`. PHP parses the example under both settings. Copying it verbatim exposes source. |
| `vips/worker.min.js` | `<?=` at 12568408 and 12900451 | Both occur in the inline `vips-heif.wasm` string used to populate a byte array. With short tags on, PHP first sees `<?` at 6067702. |

The three fonts and the worker fail PHP parsing with `short_open_tag` both
off and on. They look like incidental matches in these specific inputs.
That observation cannot establish a general exception. A malformed echo
can precede a complete PHP snippet, as in `broken.bin`. In `broken.js`
even the second, valid snippet uses only an echo tag. A NUL prefix,
a JavaScript comment, a parse failure or a change of suffix cannot prove
that a readable resource is free of source.

**Remaining blocker.** The probe only builds readable controls without any
`<?` byte pair. This conservative boundary covers PHP opening tags in the
tested configurations. The current audit also accepts `<? echo 42; ?>` in
`short.js` as a resource. SDK PHP here enables short tags under `php -n`,
and the snippet parses as PHP with that setting. The runner reports this
gap and removes the file before any build. The four apparent collisions
remain blocked pending a safe way to distinguish data from source. The
loader example needs to stay out of readable resources even if the other
four can eventually be admitted.

## Run offline

Use Python 3.9+, Composer 2.4+ on PATH (a PHP script or PHAR), a C toolchain,
cached Cargo dependencies and an [embedded SDK](../../../docs/embedded.md).
From the repository root, set `PHPC_EMBED_RUNTIME` to the SDK installation.

~~~sh
CARGO_BUILD_JOBS=2 cargo build --offline --locked
fixture=compatibility/applications/asset-classification
python3 -B "$fixture/check.py" --phpc target/debug/phpc
~~~

To repeat the distribution analysis, use the core ZIP from the
[WordPress download instructions](../wordpress/README.md#acquire-the-pinned-inputs).
The optional check reuses the [pin and five paths](../wordpress/check.py),
reads only those members after verifying SHA-256, and audits their bytes
under the discovered `lang/` directory. No WordPress code is executed.
The plugin, database and Composer download from that exercise are unnecessary.

~~~sh
python3 -B "$fixture/check.py" --phpc target/debug/phpc \
    --wordpress-zip "$inputs/wordpress-7.1.5.zip"
~~~

The [driver](check.py) creates a disposable Composer project without
dependencies, plugins, scripts or network access for Composer.

1. [Tokenize and parse](tags.php) under both short-tag settings without
   evaluating the input. Audit bare short tags and optional distribution
   bytes separately. Neither goes into a build.
2. Require all 13 audit blockers and a failed strict embedded build
   with a diagnostic for every original sample and no executable. The five
   small samples model byte patterns only. Controls include mixed HTML,
   executable echo tags, binary prefixes, malformed input and identical PHP
   under `.php`, `.php.js`, `.woff2` and no suffix. Only `.php` is a module.
3. Build a clean inventory without exclusions. Compare four independent
   reads against the original bytes with stock PHP and the relocated
   [entry point](main.php), including NULs, invalid UTF-8, CRLF and a
   renamed copy. Delete the build tree before launch and clear PATH.
   Require exit 0 and empty stderr on every read. Both fixture modules
   must execute and reject source reads in the moved executable.

Exit 1 reports the known bare short-tag gap after the other checks finish.
Exit 2 indicates setup failure or an unexpected result. Exit 0 requires the
short-tag control to be blocked too. Byte parity applies only to admitted
controls. The test makes no claim about relocating the five rejected files,
serving HTTP, or validating complete font and JavaScript formats.
