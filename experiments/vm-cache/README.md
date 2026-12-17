# Can the CLI run from OPcache alone?

Run from the repository root with Python 3 and a PHP CLI that loads OPcache
via `-n -d zend_extension=opcache`. A second CLI enables the version check.

```sh
python3 experiments/vm-cache/probe.py
python3 experiments/vm-cache/probe.py php /opt/homebrew/opt/php@8.3/bin/php
```

Each invocation creates a private temporary directory for synthetic source,
cache and locks, then removes it. Every PHP call starts a new process. The
probe enables CLI file-cache-only mode, disables timestamp validation to
make a stale hit visible, and sets file update protection to zero so a new
file can be cached immediately. These settings apply only to the probe.

## Observed on macOS arm64, PHP 8.4.29 and 8.3.38 (NTS)

- **Disk hit.** The cold script printed A and wrote a nonempty `.bin`.
  After replacing the script with B, plain `php -n` printed B, while the
  cached CLI still printed A. Recompiling the current source would print B.
- **Different builds.** With the same source path and cache root, the other
  CLI printed B and wrote under a different system ID. The first still
  printed A. Both orders passed. This shows separate lookups for these
  builds. No foreign bytecode was forced into either runtime.
- **Missing and moved entry.** Moving the file left the warm cache behind.
  The original CLI path failed to open (exit 1). The same filename in a new
  directory printed B with the new `__FILE__` and wrote a separate cache
  entry mirroring its absolute path.
- **Empty cache file.** As the final check, the probe truncates the moved
  entry's cache to zero bytes. With source present, `opcache_compile_file()`
  logged a read warning, succeeded and rebuilt a nonempty file without
  executing the script. This says nothing about malformed bytecode bodies
  or safe handling of untrusted artifacts.

The stock CLI still needs an entry file. This experiment establishes disk
reuse at a fixed path and leaves source-free module loading open. Next,
prototype a loader pinned to one Zend build with stable logical module paths.
Check build identity and payload integrity before loading, then test entry
and sibling include resolution after removing the sources and moving the
bundle. Keep source compilation available for generated PHP.
