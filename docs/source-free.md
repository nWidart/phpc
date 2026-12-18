# Source-free PHP applications

The experimental macOS standalone builder can package an installed Composer project as one executable containing a private PHP runtime, compiled Zend modules, a native extension and resources. Use trusted inputs and a production dependency tree. No framework flag is required.

~~~sh
cargo build --release --locked
target/release/phpc audit /path/to/console.php > /tmp/plan.json
target/release/phpc standalone --composer-vm --no-source /path/to/console.php target/my-command
PHPC_TRACE=1 PHPC_VM_TRACE=1 target/my-command quote
~~~

The [framework setup](../examples/frameworks/README.md) provides a Symfony Console entry with a quote command. The executable needs a compatible Mac and a writable private temporary directory that permits execution. The existing [launcher](standalone.md) still extracts the runtime, native extension and resources, stages requested bytecode and runs the bundled CLI as a child. It creates a temporary error stub for the initial CLI open. The application and its dependencies are supplied as compiled modules. Never embed secrets. Bytecode, resources, debug metadata and native code can reveal strings and logic.

## Audit and build

The audit runs [Composer discovery](composer.md#discovery) and PHP tokenization without loading the application. It prints a JSON inventory. An audit can succeed with blockers so callers can inspect all of them.

- `entry` and `warnings` identify the selected script and unresolved discovery assumptions.
- `plan.modules` lists the entry, including an extensionless one, and discovered PHP, PHP-numbered, PHTML and INC files eligible for VM compilation. This includes the generated Composer loader, eager files, configuration, application code and vendor scripts outside the optimized class map.
- `plan.resources` lists the original resource bytes that would remain readable.
- `plan.blocked` maps each rejected file to its reason. Blade templates, embedded compiler payloads, unparseable modules, unsupported paths and PHP opening tags in unclassified resources stop the strict build. Even examples in documentation can trigger this conservative check.

The builder repeats the check on staged files after applying native rewrites. Every proposed module must produce bytecode before the executable can be published. Zend can still run the original logic inside a compiled module if a native check fails. Other build modes keep their existing source policies.

The inventory covers discovered files. Dynamic code can still open external files, use extensions or generate code at runtime. Review discovery warnings and test the actual application without the original tree. This mode does not sandbox the application, prove dependency completeness or prevent it from generating new PHP. Module names currently use ASCII letters, digits, dot, underscore, slash, hyphen and @, with no double dots and fewer than 1,024 bytes.

## Logical paths

The path index presents modules and resources under `/__phpc__/`. It builds directories from the packaged names and leaves unloaded code in the archive. The same lookup works for explicit [VM bundles](bundles.md) and their standalone form. The mixed vendor-only mode keeps its previous physical tree.

- Use paths relative to `__DIR__`. File constants, included paths and reflection use logical names. A bare sibling include can resolve against the executing module after PHP's normal lookup misses. Dot-relative names still address the working directory.
- `file_exists`, `is_file`, `is_dir`, string `realpath` calls, `scandir` and `DirectoryIterator` can see virtual paths. Normal nonvirtual paths still use the host filesystem. Resources support read streams.
- Compiled modules have synthetic file metadata and no original source stream. Source reads, tokenizing the original program, exact sizes and modification times, source edits, arbitrary stream wrappers, virtual working directories, host globbing and code relying on OS-level access to virtual paths remain outside the guarantee. Put writable state outside the virtual tree.

## Verification

On macOS arm64, a moved Symfony Console 7.4.27 executable produced the same subtotal as stock PHP with an empty PATH and sandbox rules denying reads from the build application, its moved copy and Homebrew locations. With PHP 8.4.29 the 12-package build compiled 429 modules. The command loaded 139 on both cold and warm runs, dispatched the pricing method natively once and left zero PHP files in its private cache. PHP 8.3.38 required a separately resolved compatible dependency set because the original lock required PHP 8.4.1. That 11-package build compiled 428 modules and loaded 137, again matching the stock response on both launches.

The [offline Composer tests](../tests/source_free.rs) delete the original project and exercise non-optimized PSR-4 loading, eager functions, config, assets, dynamic method calls and reflection. The [VM tests](../tests/vm.rs) compare independent scripts with stock PHP across generators, fibers, enums, attributes, exceptions, references, magic methods and virtual file operations.

The Laravel 13.48.0 release fixture remains on the mixed path. The audit listed 6,139 module candidates, 424 resources and 174 blockers. These were 80 Blade templates and 94 files containing PHP tags, including generator stubs, documentation and extensionless commands. Build-time template handling and an explicit resource policy are still needed. Silently dropping them could change behavior.
