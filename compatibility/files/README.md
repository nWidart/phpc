# Includes and filenames across VM layouts

The [PHPT driver](../README.md) runs each entry with stock PHP, `phpc run`
and a packed VM. The following commands use only local fixtures. Build the
release compiler first and put matching PHP and php-config on PATH.

~~~sh
for layout in --local --files; do
    python3 -B compatibility/phpt.py --php-src compatibility/files "$layout" \
        exception-file.phpt reflection-file.phpt source-read.phpt
    python3 -B compatibility/phpt.py --php-src compatibility/files "$layout" \
        --runtime-includes late-include.phpt unused-include.phpt
done
~~~

Both layouts must match the stock exit status and both output streams.
The first group checks the throwing entry, a reflected class in an included
file and reads of both sources. The second group leaves the invalid dependency
for Zend to compile only if reached. One entry catches `ParseError` on line 2
and executes `finally`. The other skips the require, writes cleanup to stderr
and exits 19. In `--files` mode the driver removes the input tree and moves
the bundle into the same path used by stock PHP.

## Probes that return 1

Use these commands separately to see the raw differences with PHP 8.3.38
or 8.4.29. Add `--json` to retain [private evidence](../README.md#runtime-identity-and-sharing-results).

~~~sh
python3 -B compatibility/phpt.py --php-src compatibility/files --files \
    late-include.phpt unused-include.phpt
python3 -B compatibility/phpt.py --php-src compatibility/files \
    exception-file.phpt reflection-file.phpt source-read.phpt
~~~

- With eager compilation, both includes fail at pack time with exit 255.
  The same happens under `--local`. Even the unused branch must compile.
  These are failures against the original entries, which exit 0 and 19.
  The report records `pack_diagnostic=DIFFER` and no VM ran. The [VM tests](../../tests/vm.rs) compare the pack diagnostic
  byte for byte with PHP running the invalid dependency on its own. They
  also reject a corrupted deferred asset before entry, even on the unused path.
- Virtual filename dumps satisfy EXPECTF but retain the byte lengths of
  `/__phpc__/` paths. Root translation leaves those lengths intact, so the
  two results are `EXPECTATION_MATCH` and remain strict failures.
- A [virtual bundle](https://nwidart.github.io/phpc/guides/compiled-bundles/) exposes logical filenames but
  cannot supply PHP source bytes. The source-read probe fails at runtime.
  Use physical files for code that reads its source. A moved `--files`
  bundle distributes readable PHP.

The offline gate runs the physical comparisons and the Rust tests. The
latter check the exact virtual names, lengths and unavailable reads after
deleting the original files. The probes above preserve the stock comparisons
separately.
