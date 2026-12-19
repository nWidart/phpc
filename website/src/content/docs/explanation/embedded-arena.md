---
title: Loading compressed VM images
---

Rebuild the [private embedded runtime](../../guides/executable/#build-the-toolchain-once)
and relink applications to use the [reader](https://github.com/nWidart/phpc/blob/main/experiments/embedded/load.inc).
Existing executables and SDK archives keep their original loader. The image
format, compression policy, raw module selection and PHP settings are unchanged.

## Ownership and validation

The executable owns the immutable bytes and module table. The reader trusts
the builder to supply a readable range. A missing entry still returns control
to the upstream loader. The checks below detect damage before relocation.
They cannot authenticate a modified executable or validate arbitrary internal
OPcache pointers.

The SDK pins 64-bit PHP 8.4.29 NTS, non-debug, module API 20240924. The reader
checks these properties at compile time. At load time it requires file-cache-only
mode, the OPcache magic and the runtime's Zend system ID. That ID also reflects
the extension build ID, type sizes, alignment, hooks and module registry.

For compressed images the reader inflates the fixed header into a local
variable. It checks the [packer's](https://github.com/nWidart/phpc/blob/main/src/packaging.rs) 32-bit size bound
before narrowing either zlib length. Both storage modes check the script and
string regions against the remaining bytes, including alignment, the complete
persistent script at its offset and the 32-bit checksum length.

The reader saves a checkpoint and reserves the body in Zend's compiler arena.
It retains OPcache's 64-byte alignment on SSE2 and AVX builds. A compressed
body goes directly into that allocation. The stream must end exactly at both
declared boundaries. A raw body still needs one copy into writable memory.
Both paths check Adler-32 over the entire body before pointer relocation.

- Header failures occur before the arena reservation. If the allocator bails
  out at `memory_limit`, the reader frees zlib's working state and propagates
  Zend's bailout. zlib uses its own allocator outside the PHP heap.
- A body decode or checksum failure rolls back the checkpoint before reporting
  a fatal error. Upstream OPcache retains its rollback on unserialization
  failure. Its process-memory path keeps successful allocations alive for
  PHP code and shutdown callbacks.
- PHP destroys the arena in `php_request_shutdown`. A web worker starts the
  next request with a fresh arena. Repeated includes can still grow the arena
  within a request. Each successful load needs its own writable body.

## Regression checks

From the repository root, run the first test with a C compiler and zlib.
For the remaining checks, point `PHPC_EMBED_RUNTIME` at a freshly built private
install and put its `bin` first on `PATH`.

```sh
cargo test --locked --test embedded_loader loader_checks_streams_and_rolls_back_the_arena
cargo test --locked --test embedded_loader --test embedded --test embedded_storage
cargo test --locked --bin phpc embedded::web::tests::web_worker -- --exact
```

The [C harness](https://github.com/nWidart/phpc/blob/main/tests/fixtures/embedded_loader.c) uses real zlib with a
bounded stand-in for Zend. It checks the output address, arena reservation,
explicit copies, stream cleanup and rollback while retaining an earlier
image. This counts loader operations only. A timing probe wrapping only
`uncompress` will miss the two `inflate` calls.

The [linked CLI test](https://github.com/nWidart/phpc/blob/main/tests/embedded_loader.rs) requires the same module
three times and reads its returned strings during shutdown. Stock PHP, raw
and compressed executables must agree at an 8 MiB request limit. Both linked
modes must still report memory exhaustion at 4 MiB. Registering the shutdown
callback before the loop isolates module loading from a later arena expansion
for the closure itself. The [web worker test](https://github.com/nWidart/phpc/blob/main/src/embedded/web/tests.rs)
checks nine requests per extension profile, including recovery after an
exception and an explicit exit.
