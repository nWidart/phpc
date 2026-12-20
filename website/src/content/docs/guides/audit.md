---
title: Ship an application without PHP source
description: Audit an installed Composer project, then package it as one executable that holds compiled modules instead of PHP source.
---

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

Run an audit before packaging an installed Composer project without PHP source. Replace the entry path with yours. For Laravel web apps, use the [Laravel inventory and Blade preparation](../laravel/#check-what-will-ship).

```sh
phpc audit bin/console
```

**A successful exit can still mean the build is blocked.** The audit succeeds with blockers so callers can inspect all of them. Read these JSON fields in order.

1. Review `warnings` for dependencies discovery missed.
2. Resolve every item in `plan.blocked`. For Blade views, [precompile the templates](https://github.com/nWidart/phpc/tree/main/examples/templates).
3. Check `plan.modules` for scripts and `plan.resources` for files that remain readable. Remove secrets.

If you use a [resource policy](#select-extensionless-scripts-and-omit-unused-resources), pass the same policy to both commands. For example, on macOS with the [launcher prerequisites](../executable/#macos-launcher), run

```sh
phpc audit --policy policy.json bin/console
phpc standalone --composer-vm --no-source --policy policy.json bin/console ../my-console
```

Test the executable away from the original project.

## Audit and build

For a single-process build with in-memory modules and resources, see the [embedded PHP toolchain](../executable/). The following instructions cover the extracting launcher.

The experimental macOS standalone builder can package an installed Composer project as one executable containing a private PHP runtime, compiled Zend modules, a native extension and resources. Use trusted inputs and a production dependency tree. No framework flag is required.

```sh
cargo build --release --locked
target/release/phpc audit /path/to/console.php > /tmp/plan.json
target/release/phpc standalone --composer-vm --no-source /path/to/console.php target/my-command
PHPC_TRACE=1 PHPC_VM_TRACE=1 target/my-command quote
```

The [framework setup](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md) provides a Symfony Console entry with a quote command. The executable needs a compatible Mac and a writable private temporary directory that permits execution. The existing [launcher](../executable/#macos-launcher) still extracts the runtime, native extension and resources, stages requested bytecode and runs the bundled CLI as a child. It creates a temporary error stub for the initial CLI open. The application and its dependencies are supplied as compiled modules. Never embed secrets. Bytecode, resources, debug metadata and native code can reveal strings and logic.

### Inventory fields

The audit runs [Composer discovery](../composer/#discovery) and PHP tokenization without loading the application. It prints a JSON inventory.

- `entry` and `warnings` identify the selected script and unresolved discovery assumptions.
- `plan.modules` lists the entry, including an extensionless one, and discovered PHP, PHP-numbered, PHTML and INC files eligible for VM compilation. This includes the generated Composer loader, eager files, configuration, application code and vendor scripts outside the optimized class map.
- `plan.templates` lists the subset of modules prepared by a [trusted external template compiler](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md). Their logical paths remain unchanged.
- `plan.resources` lists the original resource bytes that would remain readable.
- `plan.included` lists the paths a resource policy [added to discovery](#add-files-that-discovery-missed). Without a policy it is empty.
- `plan.excluded` lists the paths deliberately omitted by a resource policy. Without a policy it is empty.
- `plan.blocked` maps each rejected file to its reason. Unprepared Blade, TPL and Twig templates, [compiler payloads](../bundles/#compiler-payloads) after code not proven unable to read them, any compiler payload in a template, unparseable modules, unsupported paths and possible PHP opening tags in unclassified resources stop the strict build.

### Strict resource check

The audit and strict Composer builds block unreviewed resources containing the byte pair `<?`. This covers `<?php`, `<?=` and short tags even when the builder disables `short_open_tag`. It also blocks XML declarations, processing instructions, documentation examples and incidental matches in binary files. A file extension or a parse error cannot rule out readable PHP elsewhere in the file. The compiler preserves accepted resource bytes and keeps PHP modules on the separate compilation path.

The [reviewed list](https://github.com/nWidart/phpc/blob/main/src/source.php) preserves nine private Composer resources from the locked examples. Each must match both the exact project-relative path and the SHA-256 of the entire file. A path may list more than one reviewed version: Routing’s `routing-1.0.xsd` is accepted as shipped in 8.2.1 and in 7.4.27, which drops two `firewall` attributes.

- In the [Symfony Console example](https://github.com/nWidart/phpc/blob/main/examples/frameworks/symfony/composer.lock), DependencyInjection 7.4.27 ships `services-1.0.xsd`. Its only `<?` starts the XML declaration.
- In the [Laravel example](https://github.com/nWidart/phpc/blob/main/examples/frameworks/laravel/composer.lock), Guzzle’s upgrade guide and six Symfony schemas contain XML declarations or a stylesheet instruction. Laravel’s exception renderer uses `<?` inside JavaScript.

A renamed or changed file containing `<?` remains blocked. Review the actual bytes again when updating dependencies. Public web assets and private Vite manifests have no exceptions.

With PHP 8.4 and the [framework setup](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md) dependencies cached, run the offline regression check from the repository root. It audits Symfony without exclusions and tests all nine resources, renamed copies, single-byte edits and appended PHP with short tags off and on.

```sh
cargo test --locked --test source_free locked_framework_resources -- --ignored
```

The builder repeats the check on staged files after applying native rewrites. Every proposed module must produce bytecode before the executable can be published. Compiler warnings are recorded for replay when a module loads. Unused modules stay quiet. Zend can still run the original logic inside a compiled module if a native check fails. Other build modes keep their existing source policies.

## Select extensionless scripts and omit unused resources

Review the complete inventory first. A production CLI might need to load an extensionless command while never reading a Markdown example or a code generator stub. Supply a JSON object with exact, project-relative paths from the audit. Either array may be omitted.

```json
{
  "modules": ["lang/command"],
  "exclude": ["lang/example.md", "lang/model.stub"]
}
```

```sh
target/release/phpc audit --policy policy.json path/to/main.php
target/release/phpc standalone --composer-vm --no-source --policy policy.json path/to/main.php target/my-command
```

- Each added module must be extensionless and start with a PHP opening tag, optionally after a shebang. It still has to parse and compile. The entry is already a module by default.
- Only files ending in lowercase `.md` or `.stub` can be excluded. Discovery protects the entry, Composer eager files, recognized class map targets and recognized literal includes. It cannot infer arbitrary dynamic reads, plugin use or future generator commands. Review each exclusion for the specific workload.
- Unknown fields, glob patterns, repeated paths, paths outside the inventory and conflicts are errors. Omitted resources are absent from both the executable payload and its virtual directory index.

The [offline exercise](https://github.com/nWidart/phpc/blob/main/tests/resource_policy.rs) removes the build tree and checks the moved executable, including both file visibility and the compiled command. Test your own application with the same policy and without access to the build tree.

## Add files that discovery missed

Discovery packages only PHP files from the conventional root directories and follows only literal includes. It does not see a data file read by path, such as `config/labels.ini`, or a PHP file included from a computed path, such as `include __DIR__."/partials/{$part}.php"`. Without the file, the moved executable fails where stock PHP succeeds. Discovery reports the computed include as an `unresolved include expression` warning. It reports nothing for a missed data file.

List each missing file in `include`. Discovery adds only these exact paths and still never runs the project. It accepts no directories or patterns.

```json
{
  "include": ["config/labels.ini", "partials/footer.php"]
}
```

```sh
target/release/phpc audit --policy policy.json path/to/main.php
target/release/phpc standalone --composer-vm --no-source --policy policy.json path/to/main.php target/my-command
target/release/phpc standalone --embedded --composer --policy policy.json path/to/main.php target/my-command
```

- `plan.included` repeats the list. Each file is then classified like any discovered file. A PHP, numbered PHP (such as `.php8`), PHTML or INC file becomes a module. Any other file is a resource and is blocked if it contains `<?`. To compile an included extensionless script, also list it in `modules`.
- Discovery follows the literal includes of every included module, under `vendor/` too, and of every module those includes reach. This includes an inventoried package file that default discovery never scans, and an extensionless file listed in `modules`. Each file is scanned once, so include cycles end. A missing literal target fails discovery. Included data files and unrelated package files are not scanned.
- Write each path relative to the Composer root, as one existing regular file, spelled exactly as on disk. Absolute paths, `.` or `..` segments, repeated slashes, glob characters, different letter case, symlinks anywhere in the path and directories are errors.
- Discovery's exclusion list still applies. Environment files, version control directories, `auth.json`, keys and certificates, SQLite databases, logs, `storage`, `bootstrap/cache` and `node_modules` cannot be included.
- A path that discovery already found, a repeated path and a path in both `include` and `exclude` are errors. This keeps the list limited to files discovery missed, so review it again when discovery changes.
- The unresolved include warning remains, because discovery still cannot evaluate the expression. Without `include`, discovery and the default policy are unchanged.
- `phpc serve` and `build --web --composer` accept the same field. Laravel preparation rejects it. Move such files into a scanned location instead.

The [offline exercise](https://github.com/nWidart/phpc/blob/main/tests/policy_include.rs) compares stock PHP with moved VM and embedded executables after deleting the project. It checks exit status, stdout and stderr, and that the default policy still omits both files.

## Compile templates

Plain PHP and PHTML views use the normal module compiler. For other engines use the [template preparation guide](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md). The optional build step runs a trusted adapter separately, records hashes of the template and generated PHP, and writes a policy alongside the generated files outside the project. Audit and build verify the inputs without running the adapter. A runtime loader must evaluate the compiled module at the original logical path. The example uses Laravel’s Blade compiler and view engine.

## Logical paths

The path index presents modules and resources under `/__phpc__/`. It builds directories from the packaged names and leaves unloaded code in the archive. The same lookup works for explicit [VM bundles](../bundles/) and their standalone form. The mixed vendor-only mode keeps its previous physical tree.

- Use paths relative to `__DIR__`. File constants, included paths and reflection use logical names. A bare sibling include can resolve against the executing module after PHP's normal lookup misses. Dot-relative names still address the working directory.
- `file_exists`, `is_file`, `is_dir`, string `realpath` calls, `scandir`, directory iterators and `SplFileInfo::getRealPath()` can see virtual paths. Normal nonvirtual paths still use the host filesystem. Resources support read streams.
- On hosts with libc `GLOB_ALTDIRFUNC`, absolute `glob()` patterns under `/__phpc__` search packaged modules and resources. The [differential checks](https://github.com/nWidart/phpc/blob/main/tests/virtual_glob.rs) cover wildcards, nested directories, hidden names, flags and brace expansion where supported. The matcher returns `false` beyond 64 slashes, eight opening braces or eight commas in brace mode, or on exhausting 100,000 directory and stat callbacks. Unsorted order can differ. Host patterns and local bundles retain host behavior. The virtual root cannot enumerate the host parent.
- Compiled modules have synthetic file metadata and no original source stream. Source reads, tokenizing the original program, exact sizes and modification times, source edits, arbitrary stream wrappers, virtual working directories, `GlobIterator` and code relying on OS-level access to virtual paths remain outside the guarantee. Put writable state outside the virtual tree.

## Limits

The inventory covers discovered files. Dynamic code can still open external files, use extensions or generate code at runtime. Review discovery warnings and test the actual application without the original tree. This mode does not sandbox the application, prove dependency completeness or prevent it from generating new PHP. Module names currently use ASCII letters, digits, dot, underscore, slash, hyphen and @, with no double dots and fewer than 1,024 bytes.

## Verification

On macOS arm64, a moved Symfony Console 7.4.27 executable produced the same subtotal as stock PHP with an empty PATH and sandbox rules denying reads from the build application, its moved copy and Homebrew locations. With PHP 8.4.29 the 12-package build compiled 429 modules. The command loaded 139 on both cold and warm runs, dispatched the pricing method natively once and left zero PHP files in its private cache. PHP 8.3.38 required a separately resolved compatible dependency set because the original lock required PHP 8.4.1. That 11-package build compiled 428 modules and loaded 137, again matching the stock response on both launches.

The [offline Composer tests](https://github.com/nWidart/phpc/blob/main/tests/source_free.rs) delete the original project and exercise non-optimized PSR-4 loading, eager functions, config, assets, dynamic method calls and reflection. The [VM tests](https://github.com/nWidart/phpc/blob/main/tests/vm.rs) compare independent scripts with stock PHP across generators, fibers, enums, attributes, exceptions, references, magic methods and virtual file operations.

The Laravel 13.48.0 quote fixture on PHP 8.4.29 compiled 6,225 Zend modules including 80 Blade views, plus two native methods and 424 resources. Its [HTTP policy](https://github.com/nWidart/phpc/blob/main/examples/templates/http.json) selected five extensionless commands and excluded 81 unused stubs and eight documentation files. A relocated executable matched stock Blade and JSON across three launches with an empty PATH and sandbox rules denying reads of the application, generated artifacts, build state and Homebrew. It left zero PHP files in the launcher cache. Laravel created `services.php` and `packages.php` in external state. Only the views used by the fixture were exercised.

The [nested-view check](https://github.com/nWidart/phpc/blob/main/examples/templates/check.py) on Laravel 13.46.0 deleted its temporary project and generated PHP before launch. It checked the layout, repeated partials, escaping, glob lookup, exact traces and JSON responses. Neither run establishes support for arbitrary applications, Artisan generators, all view compiler settings or third-party engines.
