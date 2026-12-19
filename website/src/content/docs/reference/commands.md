---
title: CLI commands and variables
---

Run `phpc --help` (`-h`) for common commands or `phpc` with no arguments for the full usage summary. Use `phpc --version` (`-V`) to print the compiler version. Help and version flags work without PHP.

## Check the installation

Run `phpc doctor` from any directory. It prints the PHP version and binary path, checks for PHP 8.3 or 8.4 NTS with the tokenizer enabled under `php -n`, then runs a small script in a temporary directory. `OK  phpc run` means the script produced the expected result and a native call trace. This exercises the C compiler, PHP headers and extension loader.

With the [phpc SDK](../../getting-started/install/) or an explicit `PHPC_EMBED_RUNTIME`, the check also builds an executable and verifies its native trace. The Docker trial and compiler-only installs without a runtime report `SKIP  phpc compile`. That skip is expected and does not affect the exit status. A failed check exits with status 1 and prints the error on stderr.

The check uses its own script and leaves project files alone. It does not check Composer dependencies or web server configuration.

## Commands

Build commands need a new output path. The Docker starter can also restore missing files.

| Command | What it does |
|---|---|
| `phpc doctor` | [Tests native execution](#check-the-installation) and, with the SDK, standalone compilation. |
| `phpc compile <script.php> -o <new-executable>` | Packages one CLI script and the embedded PHP runtime. Equivalent to `phpc standalone --embedded <script.php> <new-executable>`. |
| `phpc compile --docker [--offline] <script.php> -o <new-executable>` | [Builds a Linux executable using Docker](../../guides/docker/#compile-a-linux-executable). Works without a local SDK, PHP or C compiler. |
| `phpc inspect <script.php>` | Prints the functions phpc would compile, as JSON. An empty array means Zend runs everything. |
| `phpc run <script.php> [args...]` | Compiles the script, then runs it with PHP. Compiles again on every launch. |
| `phpc build <script.php> <new-directory>` | Writes a reusable `main.php` and, when something compiles, a `native.so` extension. |
| `phpc profile --composer <entry> <new-profile.json> [-- args...]` | Runs a trusted Composer entry and records [application call counts](../../guides/profile-guided/#composer-applications). |
| `phpc build --composer [--profile <profile.json>] <entry> <new-directory>` | Builds a Composer application into `<new-directory>/app` with one `native.so`. See [Composer builds](../../guides/composer/). |
| `phpc init --docker [--trust-laravel] [--images FILE\|--local]` | [Generate a Docker starter](../../guides/docker/#generate-the-same-files-with-phpc) for Composer or Laravel with Vite. |
| `phpc serve [--entry FILE] [--public-root DIR] [--trust-laravel] [--policy FILE] [-d name=value ...] [--port PORT] [--workers N]` | [Preview an installed Composer project](../../guides/web/) with a cached web build. |
| `phpc build --web [--public-root DIR] [--composer\|--trust-laravel [--policy FILE]] [entry.php] -o FILE` | Builds a [web executable](../../guides/web/#export-one-executable) with a Rust HTTP server and embedded PHP. |
| `phpc discover <entry>` | Prints the packages, files and warnings a Composer build would include, as JSON. |
| `phpc audit [--laravel] [--policy FILE] <entry>` | Checks whether a Composer application can be built without PHP source. See [source-free builds](../../guides/audit/). |
| `phpc standalone --embedded ... <script.php> <new-executable>` | Builds one executable that contains PHP. See [embedded runtime](../../guides/executable/). |
| `phpc standalone [--composer\|--composer-vm] ... <script.php> <new-executable>` | Builds an executable with the macOS extracting launcher. See [standalone](../../guides/executable/#macos-launcher). |
| `phpc pack [--local\|--files] <script.php> <new-directory> [modules...]` | Packs compiled Zend modules into a bundle directory. See [bundles](../../guides/bundles/). |
| `phpc exec <directory> [args...]` | Runs a bundle made by `pack`. |
| `phpc extensions [--extension-dir DIR]` | Prints the PHP extensions available to phpc, as JSON. See [extensions](../../guides/extensions/). |

`run`, `discover`, `pack` and `standalone` also accept `--extensions name[,name...]` and `--extension-dir DIR` before their other arguments.

## Laravel options

`audit --laravel` inspects the [web application](../../guides/laravel/) without booting providers. `serve --trust-laravel` and `build --web --trust-laravel` authorize provider execution and Blade preparation. The following optimization flags are separate.

`build --composer` and `standalone --composer` or `--composer-vm` accept these experimental flags:

- `--laravel-di` speeds up repeated container resolution.
- `--laravel-http` includes `--laravel-di` and compiles common middleware lists.
- `--laravel-http=a,b,...` adds named options: `actions`, `session`, `cookies`, `history`, `transients`, `pipeline`, `routes`, `wire`, `guards`, `factories`, `injected`, `gather`, `cors`, `dispatch`.

Each option checks the exact Laravel source it rewrites and fails the build on a mismatch. See [Laravel options](../../guides/composer/#experimental-laravel-dependency-injection).

## Environment variables

Set these when you run phpc or a built application.

| Variable | Effect |
|---|---|
| `PHPC_TRACE=1` | Prints one line on stderr per native call: `phpc_native_N native` or `phpc_native_N fallback`. |
| `PHPC_VM_TRACE=1` | Traces compiled modules loaded by the Composer VM loader. Ordinary `phpc exec` bundles do not emit this trace. |
| `PHPC_INSPECT_SKIPS=1` | Makes `inspect` print why it skipped each function. |
| `PHPC_COST_MODEL=0` | Gives every eligible function a native entry at build time, including one-line wrappers that the default [scalar entry rule](../../explanation/function-discovery/#scalar-entry-costs) keeps in Zend. |
| `PHPC_ANALYSIS=1` | Prints integer ranges and remaining checks during a build. See [linked calls](../../explanation/linked-calls/#integer-range-analysis). |
| `PHPC_EMBED_RUNTIME=DIR` | Selects a private runtime for embedded builds. The phpc SDK automatically locates its own runtime. |
| `PHPC_SERVER_LIB=FILE` | Locates the Rust archive for web builds. Defaults to `$PHPC_EMBED_RUNTIME/libphpc_server_v1.a`. |
| `PHPC_HOST`, `PORT` | Set the web executable's bind address and port. Defaults to `127.0.0.1:8000`. Override with `--host` and `--port`. |
| `PHPC_WORKERS` | Sets the exported [HTTP server](../../guides/web/#export-one-executable) worker count. Defaults to 2. |
| `PHPC_STATE_DIR` | Absolute, private, writable state directory for Laravel web apps. The existing `APP_KEY` is also required. |
| `PHPC_STARTUP_TRACE=1` | Prints launcher startup intervals in microseconds (macOS launcher). |
| `PHPC_CACHE_TRACE=1` | Prints which launcher caches were published, verified or used privately (macOS launcher). |

Each Laravel option has its own trace variable, such as `PHPC_DI_TRACE`, `PHPC_ROUTE_TRACE` and `PHPC_WIRE_TRACE`. [Composer builds](../../guides/composer/) lists them with their options.
