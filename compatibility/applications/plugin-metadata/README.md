# Plugin discovery without source streams

**Partial result.** An application that explicitly looks up a public plugin
name can activate the compiled plugin and load it on the next request.
The unchanged bounded read still warns and fails. [The probe](check.py)
exits **1** for this result, including when a previously activated plugin
renders the right text after a warning.

This isolates the [WordPress header probe](../wordpress/README.md#isolate-the-header-read).
It models one candidate at a time, the Plugin Name field, an activation
hook and a later request. It does not run WordPress, enumerate plugins,
implement every header syntax or test an integration with WordPress.

## Reproduce

Run from the repository root with Python 3.9+, a C toolchain, Rust and
the [embedded SDK](https://nwidart.github.io/phpc/guides/embedded/). The first check needs
only Python. The rest can run offline with cached Cargo dependencies.

~~~sh
fixture=compatibility/applications/plugin-metadata
python3 -B "$fixture/test_check.py"
CARGO_BUILD_JOBS=2 cargo build --offline --locked
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
python3 -B "$fixture/check.py" --phpc target/debug/phpc
~~~

Set `PHPC_EMBED_RUNTIME` to your SDK installation if it differs. Exit 2
means setup failed or a result changed. Review any new stream behavior
before changing the expected failure. A successful read could expose
source bytes.

## What the two lookups measure

- **Raw.** [The entry](main.php) checks file metadata, reads up to 8,192
  bytes and looks for a name on a line in that prefix. It also performs
  the read when booting an already active plugin. A successful activation
  prints a SHA-256 digest of the name so even an accidental match inside a
  string literal can be checked without printing the matched text.
- **Metadata.** The application opts into a separate lookup in both places.
  At build time, `PUBLIC` declares two exact basenames and public names.
  The builder checks a restricted ASCII spelling and a complete leading
  docblock inside the prefix. It rejects a stale or invalid declaration
  before writing the map. Only the declared pairs go into a generated PHP
  array compiled as a module. The optional Version field, comments, body
  and raw prefix stay out of the map. There is no source fallback or
  synthetic stream. Changes require a rebuild.

Stock SDK PHP runs with `-n`. The driver compiles the entry, name map and
nine variants of [one plugin](plugin.php), moves just the executable,
deletes the staging tree and runs with an empty PATH. It checks exit,
stdout and stderr byte for byte against fixed expectations, plus the
complete contents of each external state directory after each process.
The activation hook writes the plugin basename and suffix. A separate
request loads the selected module and renders `Hello!` instead of the
inactive `Hello`. Failure must leave no activation file.

## Observations

On macOS arm64 with PHP 8.4.29, I ran the probe with phpc at `3a4be3c`
and an SDK built before #135, then at `d84c134` with the
[arena loader](https://nwidart.github.io/phpc/explanation/embedded-arena/) SDK. Each build contained
11 VM modules and zero resources. Both runs produced the same diagnostics
and state. Stock and moved metadata agreed on all nine candidates.
The table shows fresh activation.

| Candidate | Stock raw | Moved raw | Stock and moved metadata |
| --- | --- | --- | --- |
| Declared greeting | Active | Warning, inactive | Active |
| Declared docblock ends at byte 8,192 | Active | Warning, inactive | Active |
| Missing, empty or missing colon | Inactive | Warning, inactive | Inactive |
| Header beyond byte 8,192 | Inactive | Warning, inactive | Inactive |
| Name split at byte 8,192 | Active with truncated name | Warning, inactive | Inactive |
| Valid undeclared header | Active | Warning, inactive | Inactive |
| Header-like line inside a nowdoc | Active | Warning, inactive | Inactive |

Inactive results exit 5 with `Plugin header missing\n` on stderr. On the
moved raw path stdout also contains a leading newline, the following
warning and a trailing newline for the corresponding basename.

~~~text
Warning: file_get_contents(/__phpc__/plugin/fixture.php): Failed to open stream: operation failed in /__phpc__/main.php on line 5
~~~

For all five stock raw activations, copying just the state file to the
moved run produced exit 0 and the same warning before `Hello!\n`. This
still fails the output comparison.

## Compatibility boundary

A name map suffices for cooperating code that needs only the declared
field. Unmodified `get_file_data()` asks for the actual bytes of a PHP
file. The prefix can include executable code, partial lines and unrelated
strings, even an entire small plugin. Returning a reconstructed comment
would change offsets, length and contents for other readers. Arbitrary
reads, seeks and source inspection require the original bytes. Shipping
them would violate the [source-free contract](https://nwidart.github.io/phpc/guides/source-free/#logical-paths).
Compiled modules remain includable, and their strings and bytecode can
still be inspected. This experiment provides no secrecy guarantee.
