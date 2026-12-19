---
title: Package a Composer project
description: Build a Composer project into a directory for a matching PHP installation, then adjust discovery, native dependencies and the experimental Laravel modes.
---

For a web executable, [serve a Composer app](../web/) or [build with Docker](../docker/). This guide builds a directory for use with a matching PHP installation. It then covers discovery, the optional native and Laravel modes, and the limits.

For a framework app, follow the [Laravel](../laravel/) or [Symfony](../symfony/) guide. Each covers writable state, environment variables and the web entry point.

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

## Inspect the file list

Start in a trusted Composer 2 project with a completed installation and the default `vendor/` layout. Use a clean production install with `--no-dev`. An optimized class map makes missing files easier to diagnose. Replace `console.php` with your entry path throughout.

```sh
composer install --no-dev --classmap-authoritative
phpc discover console.php
```

Check the JSON for missing files and unresolved includes. phpc starts at the nearest parent `composer.json`. It includes installed packages, even unused ones, and follows simple literal includes. Check dynamic paths yourself. See [Discovery](#discovery) for the full file list.

## Build and run

Choose a new directory outside the project. All builds require a fresh output name.

```sh
phpc build --composer console.php ../build-cli
php -d "extension=$PWD/../build-cli/native.so" ../build-cli/app/console.php
```

The directory build contains a generated extension, its C source and an `app/` tree with paths relative to the project root. Use the same PHP build to run it. Test from another directory with the source tree unavailable. Check templates, translations and any files loaded at runtime. Keep secrets and writable state outside the build, as [State and limits](#state-and-limits) describes.

For one distributable file, [build an executable](../executable/). From a clone of the repository, these commands run the same steps and add a standalone. For a working example see [Symfony Console and Laravel](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md).

```sh
target/release/phpc discover path/to/console.php
target/release/phpc build --composer path/to/console.php target/my-project
php -n -d "extension=$PWD/target/my-project/native.so" target/my-project/app/console.php quote
target/release/phpc standalone --composer path/to/console.php target/my-console
PHPC_TRACE=1 ./target/my-console quote
```

The standalone embeds the `app/` tree, the extension and the macOS PHP runtime. The launcher passes the caller's working directory and arguments through to the entry.

To select wrappers from a trusted CLI workload, [collect and apply a call profile](../profile-guided/#composer-applications). This uses the same application inventory and keeps cold methods callable through PHP.

## Discovery

Use [the optional reachability report](../composer-reachability/) to trace entry dependencies and inspect unresolved dynamic loads.

The entry may be nested or extensionless. The nearest enclosing `composer.json` determines the project root. `discover` prints the relative entry, sorted package and file lists and warnings as JSON. Discovery reads Composer data and tokenizes application files without invoking the autoloader or evaluating project code.

- The scanner checks required packages against installed names, replacements and providers in `vendor/composer/installed.json`. It includes complete installed package directories, including transitive dependencies and their resources. This conservative policy includes installed optional or development packages too. Composer remains responsible for version selection and lock consistency.
- It collects Composer's generated loader files, checks conventional generated file and class maps, and follows root PSR-4, PSR-0, class map and files declarations. It follows simple literal includes rooted at `__DIR__` or `dirname(__DIR__)`. It includes PHP files under `app`, `bootstrap`, `routes` and `config`, plus `lang` and `resources/lang` resources. It scans `resources/views`, `views` and `templates` for PHP, INC, PHTML, TPL and Twig files. The [strict mode](../audit/#compile-templates) supports precompiled views.
- Missing packages, missing mapped files, unsupported install paths, linked inputs and missing recognized includes fail discovery. Dynamic application includes, unrecognized generated mappings and missing PHP extensions produce diagnostics. Inspect the warnings before shipping. Directory roots must be named subdirectories. Root-wide mappings, class map globs and alternate vendor directories are unsupported.
- Discovery cannot prove that arbitrary PHP code will find every runtime resource. It does not interpret framework configuration, inspect dynamic reads in vendor code, chase plugins outside the installed tree or infer arbitrary application assets. Exercise each needed path after removing the source tree. For source-free builds, a resource policy can [add exact files that discovery missed](../audit/#add-files-that-discovery-missed).

## Native dependency selection

By default, only application files enter native analysis. To include a trusted library, set `PHPC_NATIVE_VENDOR` at build time to one or more exact installed package names separated by commas. Each name can be a direct or transitive dependency. Composer discovery still packages the complete installation. You supply no list of PHP files. `phpc serve` forwards this selection to the web build and caches each distinct set of selected packages separately.

For example, after [installing the locked fixtures](https://github.com/nWidart/phpc/blob/main/benchmarks/coverage/apps/README.md#run-the-matrix), run these commands from the repository root.

```sh
entry=benchmarks/coverage/apps/psr7.php
PHPC_NATIVE_VENDOR=guzzlehttp/psr7 target/release/phpc discover "$entry"
PHPC_NATIVE_VENDOR=guzzlehttp/psr7 target/release/phpc build --composer "$entry" target/psr7
PHPC_TRACE=1 php -n -d "extension=$PWD/target/psr7/native.so" target/psr7/app/psr7.php
```

`discover` reports the sorted selection in `native_packages` when enabled. Unknown packages, metapackages, duplicates, wildcards, whitespace and empty names fail discovery. Omit the variable for the default. Selecting a package only makes its files candidates. In this example the build maps one application function, `remainingBytes`. Guzzle's status-code getter stays in PHP. Check both the file names in the build log and the dispatch trace before attributing a call to a dependency.

- The compiler looks for strict UTF-8 `.php` files below each selected package root. Generated Composer loaders, nested vendor trees, Blade templates and unselected packages keep their original code. An optional script rejected by the target PHP tokenizer stays untouched in reusable builds. [Source-free builds](../audit/) still require every packaged PHP module to compile.
- Vendor candidates always use the [scalar entry rule](../../explanation/function-discovery/#scalar-entry-costs). A small helper can still be inlined or retained for a live cross-file guard. The application's own cost setting stays independent. The usual method lookup, input checks and overflow replay apply.
- Use the same variable with `standalone --embedded --composer` to include eligible helpers in a single executable. With [Composer call profiles](../profile-guided/#composer-applications), use the same set of packages for training and building. A changed set requires new training, even if neither set yields a wrapper.
- Start with a small selection. Analysis tokenizes candidate files at build time, including code a workload never loads. Most framework methods still run through Zend. The [offline integration tests](https://github.com/nWidart/phpc/blob/main/tests/vendor_native.rs) exercise native eager and lazy dependencies, overflow and execution after removing the installation.

## Native dispatch and filesystem behavior

The compiler first analyzes strict application files independently, then resolves eligible calls across the application. One extension supplies numbered helpers for all of them. The build log maps helper numbers to file, line and qualified name. The compiler remaps JSON decoder and consumer references as it combines files. For [cross-file inlining](../../explanation/linked-calls/), the compiler follows up to eight file boundaries and verifies every required wrapper against the live Zend function table at dispatch. Set `PHPC_ANALYSIS=1` during the build to see transitive dependencies and proven integer ranges. The original autoloader, dependency injection container and PHP method lookup choose the call target at runtime. Checked arithmetic runs inside eligible methods and falls back to the original body on overflow. Set `PHPC_TRACE=1` to see actual dispatch.

The default `--composer` mode stores **readable PHP source** for Zend, including the rewritten application methods. This allows physical file checks, directory iteration, reflection, Composer path resolution and Blade template reads. Paths point into the relocated tree.

## Source-free applications

Use [the strict builder](../audit/) to compile the entire discovered PHP inventory, including Composer bootstrap files and the entry. Run `phpc audit path/to/entry` first. The vendor-only mode below remains available for applications requiring original files.

## Compiled vendor modules on macOS

Use `--composer-vm` to compile eligible vendor classes ahead of time. Generate an optimized class map during a trusted production install, for example with `composer install --no-dev --classmap-authoritative`. The [framework fixtures](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md) already do this.

```sh
target/release/phpc standalone --composer-vm path/to/console.php target/my-vm-console
PHPC_VM_TRACE=1 PHPC_TRACE=1 ./target/my-vm-console quote
```

The compiler takes vendor paths from the generated Composer 2 class map. It skips Composer internals, eagerly loaded files listed in the files map, templates, the entry and unsupported names. It tokenizes the staged candidates and leaves files containing `__DIR__`, `__FILE__`, includes, requires or `__halt_compiler` on disk. A build with no eligible modules fails. Use the source mode for projects that need every file on disk.

The bundled PHP and OPcache compile batches of up to 128 files without executing them. Each selected file is replaced by its Zend bytecode in an indexed archive. The packer compresses each module separately when that saves space. The build log reports bytecode bytes before and after packing, excluding the index and digests. The launcher's project checks cover both the archive and index. The extension verifies the Zend system ID, resolves absolute Composer paths to virtual names and stages requested modules in a [verified, reusable OPcache directory](../../explanation/embedded-runtime/#what-happens-at-launch). A missing module cannot silently fall back to a host copy. Ordinary PHP files and compiled Blade views run through Zend's source compiler. Native method selection stays the same.

`PHPC_VM_TRACE=1` prints a `phpc_vm` line per compiled module loaded. The separate `PHPC_TRACE=1` shows native kernel dispatch. This VM path uses OPcache's file cache with JIT off. It is specific to the packaged runtime.

**Vendor-only mode limits.** Reflection, stack traces and included-file lists can show `/__phpc__/vendor/…`. This mixed mode has no virtual filesystem for ordinary file reads, directory scans, relative includes or `file_exists` checks on removed sources. Code that derives resources from another class's reflection path can break even with the token exclusions. Test all required paths after relocation. Application PHP, unmapped files, configuration and templates remain readable. Compiled modules can still reveal literals.

## Supported Laravel sources

Both optional modes accept Laravel 13.46.0, the tagged 13.48.0 release and [three specific benchmark revisions](../../benchmarks/reports/laravel-revisions/). The four newer trees share a version string. The compiler distinguishes them by the contents of Application, Arr, Route and Pipeline, then checks the files used by each enabled optimization against the same revision. A new combination of checked files requires review. This checks the selected framework paths only. It does not authenticate the complete project or infer compatibility for other 13.x versions.

## Experimental Laravel dependency injection

For an opt-in trial, use `phpc build --composer --laravel-di entry output` or `phpc standalone --composer-vm --laravel-di entry output`. The source standalone also accepts the flag after `--composer`. The compiler verifies the exact SHA-256 contents of Laravel's Application and Container files before inserting guarded PHP in staged copies. A mismatch in a checked file causes an explicit build error. A failed reusable build can leave staged files in its output directory. Use a fresh output directory for a retry. Omit the flag for regular Composer behavior. See the [warm request comparison](../../benchmarks/reports/laravel/).

The fast paths target the exact framework Application class. They check current aliases, live instances, parameter overrides, deferred providers, contextual bindings and before-resolution hooks. The first regular build can record plain required constructor type names for up to 1,024 canonical classes per process. Each hit rechecks the dependencies and constructs a fresh object. Missing instances, complex aliases, attributes, optional or variadic parameters, self-building classes and custom applications use the ordinary reflection path as needed. Normal extenders, shared-instance handling and resolution callbacks remain in place. Set `PHPC_DI_TRACE=1` for instance and construction traces.

This is a version-specific PHP specialization running under Zend. The generated PHP contains additional local and static variables visible to introspection. It assumes the packaged framework classes and ordinary Laravel container state. Replacement autoloaders, reflection-based changes to framework internals and arbitrary long-running application state are outside the verified scope. The benchmark reuses the fixture's kernel in one process and does not establish worker safety for other applications.

## Experimental Laravel HTTP

Use `phpc build --composer --laravel-http entry output` or `phpc standalone --composer-vm --laravel-http entry output`. This includes the DI changes. The source standalone accepts the same option after `--composer`. The compiler also checks the original Laravel Router, MiddlewareNameResolver, SortedMiddleware, both Pipeline files and the HTTP Kernel before rewriting those files.

By default, for the exact Router, the generated C extension expands plain string aliases and one level of groups from live arrays. It returns a fresh list when names are unique and already in priority order. It reads no more than 64 inputs, 64 priorities and 64 expanded names. The original resolver loads Laravel's sorting classes first. The helper does no autoloading. When a priority lookup would need a missing class, an inherited priority or a reorder, PHP resolves the original inputs. Exclusions, closures, parameters, references in inspected values, nested groups and duplicate names also take the regular path. There is no cross-request list cache.

The staged HTTP pipeline and kernel skip parameter splitting for ordinary class names. Laravel still resolves the middleware instances separately during handling and termination and retains the original calls, callbacks and exception handling. `PHPC_HTTP_TRACE=1` writes `phpc_http native N` for each successful native resolution of N names. It is separate from application kernel and VM tracing. For the fixture, the first dispatch runs in PHP, followed by one native resolution at termination and two per warm request. This mode does not turn a Laravel application into a persistent server. See the [request checks](../../benchmarks/reports/laravel/).

### Controller injection and sessions

The plain `--laravel-http` option keeps the middleware and DI baseline. Append any comma-separated subset of `actions`, `session`, `cookies`, `history`, `transients`, `pipeline`, `routes`, `wire`, `guards`, `factories`, `injected`, `gather`, `cors` and `dispatch`, in any order, with no duplicates. For example, build the [fixture](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md) with the first two options after setup.

```sh
target/release/phpc build --composer --laravel-http=actions,session "$out/laravel/request.php" "$out/web-specialized"
target/release/phpc standalone --composer-vm --laravel-http=actions,session "$out/laravel/request.php" "$out/site-specialized"
PHPC_ACTION_TRACE=1 PHPC_SESSION_TRACE=1 "$out/site-specialized" json 3
```

**Controller injection.** At build time the compiler reads PHP tokens without loading the application. The initial subset requires a strict namespaced file, simple class imports and a final class whose first member is a public `__invoke` with two distinct, directly imported class types. The generated plan stores names. The staged dispatcher checks the exact application and dispatcher types, controller name, action and an empty list of non-null route parameters. It waits until both argument classes have loaded and verifies the live method signature once. Optional, attributed, by-reference, variadic, nullable, union, intersection and non-instantiable dependencies stay with Laravel.

Each hit calls the live container in order and skips the second lookup if the first object already satisfies the second type. It keeps transient lifetimes, rebinding, callbacks, `callAction` and the original invocation. Once resolution starts there is no replay. A thrown exception can show fewer framework frames. `PHPC_ACTION_TRACE=1` prints one `phpc_action` line per attempted plan, including attempts that throw.

**Sessions.** This mode pins additional Laravel and Carbon 3.15.2 sources. It specializes positive integer cookie delays up to 31,536,000 seconds on the exact Laravel Carbon class in UTC. Each calculation reads the clock and current lifetime and uses a PHP `DateInterval` with Carbon's `rawAdd`. The session date factory, expiry on close, XSRF handling, random generation and encryption stay in place. Other time zones, missing interval classes, custom PCRE limits and pending regex errors use the original Carbon math. No timestamp or session data is cached by the compiler.

When the exact session store has no flash metadata, or exactly the empty old/new lists, a guarded update avoids generic collection and dotted-key operations. Active flash messages, dotted-key collisions and custom stores use Laravel's implementation. `PHPC_SESSION_TRACE=1` reports `cookie`, `xsrf` and `flash` hits separately. The [matched benchmark](../../benchmarks/reports/laravel-specializations/) checks both returning and fresh sessions. As with the other staged PHP paths, profiler calls, local variables and stack traces can differ. These tests cover the fixture and the pinned classes, with no assurance for replacement autoloaders or arbitrary long-running state.

### Cookie encoding and URL history

Use `--laravel-http=actions,session,cookies,history` for the [full comparison](../../benchmarks/reports/laravel-cookies/). Each new option also works independently. Like the other Laravel options, they require exact source hashes and modify staged files only.

**Cookies.** The compiler inserts a native JSON codec into Laravel's exact `Encrypter` class. This affects other uses of that class too. It recognizes the fixed field order, 24-byte encoded IV, 64-byte MAC, empty tag and unescaped printable ASCII of the usual CBC envelope. The cap is 8,192 bytes of JSON before outer base64 encoding. The helpers do no authentication and never receive the key. Laravel still generates the IV, validates the payload and tag, checks MACs across all configured keys, calls OpenSSL and validates cookie names. The compiler retains no cookie data across calls.

The original JSON functions handle other shapes, large values, GCM, subclasses and namespaced JSON overrides. Successful native calls clear the PHP JSON error state. A miss leaves it for the original function to update. `PHPC_ENVELOPE_TRACE=1` prints `phpc_envelope pack` or `phpc_envelope unpack` on a JSON hit. Unpack happens before authentication and can appear for a rejected cookie.

**History.** Only the two literal previous URL and route writes on Laravel's exact session store change. The compiler replaces the general dotted-key setter when the attributes are an array, the parent key is absent or an array, and Arr is already loaded. Unexpected parent types and store subclasses keep the original calls. The request filters, proxy and URL handling, route lookup and dotted-key read precedence stay with Laravel. `PHPC_HISTORY_TRACE=1` reports `phpc_history url` and `phpc_history route` without values.

### Transient services and middleware termination

Use `--laravel-http=transients` alone or append `,transients` to the other HTTP options. This affects the exact Laravel Application throughout a request, including controller dependencies and middleware during handling and termination. It also checks the original Laravel Container Util source. The [matched comparison](../../benchmarks/reports/laravel-transients/) uses all five options.

* A learned constructor plan may resolve its **last** required class dependency through the live container when all preceding arguments were available as instances. It pushes the enclosing class onto Laravel's build stack and pops it even on failure. Earlier misses use reflection. Once resolution starts there is no replay. The original constructor site remains in use, though nested exception traces can contain fewer resolution frames.
* After construction, the compiler checks the current bindings, aliases, instances, extenders, cached scope decision and global callbacks. Only ordinary unbound classes already known to be transient qualify. A native helper tests the live resolving and after-resolving registrations against the actual class, parents, interfaces and aliases without autoloading. Callback maps above 64 entries each, numeric keys, applicable hooks and uncertain cases keep Laravel's normal finish with the same object. There is no cache of negative matches.
* Every middleware still goes through `make`, including classes without a terminate method. Laravel keeps its resolved flag and parameter stack updates. `PHPC_TRANSIENT_TRACE=1` prints one `phpc_transient` line per successful post-construction shortcut. `PHPC_DI_TRACE=1` separately reports constructor plans.

### Fresh middleware factories

Use `--laravel-http=factories` or append `,factories` to an HTTP option list. This specializes `Application::make` on the checked Laravel sources. It applies to any qualifying class with a `handle` method, including direct container calls outside the HTTP kernel. Existing instances keep their usual lookup. The first regular resolution teaches Laravel the binding and scope information.

On subsequent calls, the native guard checks the canonical name of an already loaded concrete PHP class. Constructors, destructors, class attributes, custom object creation, unresolved class constants and `SelfBuilding` use the ordinary path. The guard checks live callback types without autoloading, including parents and interfaces. It shares the 64-entry limit per callback map with `transients`. The two options work independently.

The staged PHP code requires the exact application class, no arguments or contextual bindings, and a resolved, unbound transient. Aliases, deferred providers, extenders, before hooks, global hooks and applicable resolving or after-resolving callbacks rule out direct creation. On a hit, PHP runs `new $abstract` inside `make`. No middleware object is cached. Termination still resolves every middleware in Laravel's order and checks for a `terminate` method. `PHPC_FACTORY_TRACE=1` prints one `phpc_factory ClassName` line per hit. See [measurements and callback tests](../../benchmarks/reports/laravel-factories/).

### Injected middleware and route gathering

`--laravel-http=injected` includes `factories`. It adds seven source-checked Laravel constructors that only store one or two required services. They belong to Authenticate, EncryptCookies, AddQueuedCookiesToResponse, ShareErrorsFromSession, PreventRequestForgery, PreventRequestsDuringMaintenance and SubstituteBindings. The native guard checks the defining file against the running framework root, including the logical root for compiled VM modules. A class supplied from a different file cannot qualify by name alone.

Each call checks the same container conditions as `factories`. It reads current aliases and instances and checks each service against the constructor's contract. PHP runs the original constructor with those objects. Subclasses, missing services, longer alias chains, incompatible values and observable hooks stay on the normal path. Errors there retain the Container constructor call site. Only class names, source paths and service types are stored in the plan. `PHPC_FACTORY_TRACE=1` prints `phpc_injected ClassName` for each hit.

`--laravel-http=gather` extends the baseline HTTP resolver to inherited priorities and moves. An exact class match wins. Otherwise the first matching interface in declaration order wins, followed by the nearest matching parent. For each inversion, the helper inserts the item immediately before the earliest higher-ranked predecessor, moving intervening unranked entries as Laravel does. The original size limits, autoload and unsupported-input fallbacks still apply. The router gathers separately in dispatch and termination, reading live aliases, groups, exclusions and priorities both times. On the exact Route class a source-checked shortcut skips an empty collection transformation after Laravel has read all class and method exclusion attributes. On the two optimized forks the framework already handles this case, so the compiler leaves Route.php intact and keeps native middleware ordering.

The two options can run independently or together. See [measurements and differential tests](../../benchmarks/reports/laravel-injected/).

### CORS service resolution

Use `--laravel-http=cors` or append `,cors` to an HTTP option list. It includes `injected` and `factories`. The compiler verifies the original Laravel HandleCors and fruitcake/php-cors 1.4.0 CorsService sources. Once the regular container has resolved both types, the staged application can call both constructors directly. The service receives its empty default options and the middleware receives the live container instance and a **fresh service**. Neither object is reused across calls. Standalone VM builds check both loaded classes against their logical source paths.

The optimization requires both classes to be unbound transients without applicable callbacks or extenders. Missing services, changed bindings, contextual arguments, aliases on either class, deferred providers and unexpected source paths take the existing container path. Each normal direct call to resolve CorsService still uses Laravel. The middleware continues to run its original skip callbacks, host and path checks, option loading, preflight handling and response header logic. `PHPC_FACTORY_TRACE=1` prints one `phpc_cors` line per direct construction of the pair. See [policy checks and worker measurements](../../benchmarks/reports/laravel-cors/).

### Lazy routing pipeline

Use `--laravel-http=pipeline` independently or append `,pipeline` to an HTTP option list. The [pipeline comparison](../../benchmarks/reports/laravel-pipeline/) uses the first six options. This version targets the exact Laravel routing pipeline with the default `handle` method and no transaction. A native guard accepts lists of 1–16 plain string names. It rejects reference elements, objects, arrays, colon parameters and static callables. Other shapes and subclasses keep the previous HTTP path.

The compiler emits bounded PHP dispatch code into the staged base Pipeline. It invokes the first step directly and builds each subsequent `$next` only when its predecessor runs. A continuation captures the names and destination for that run. It keeps its own downstream closure, so repeated calls reuse that closure while resolving middleware again through the live container. An escaped continuation keeps its pipeline alive just as an ordinary bound closure does. There is no shared cursor or cross-request closure cache.

String callability is checked at invocation. Resolved middleware can still return a Responsable, change the pipeline method, throw or call the next closure repeatedly. Routing exception handling and the pipeline's finally callback remain active. The compiler does not change termination here. Generated closures have different frames, source locations and captured variables. Code that introspects or explicitly rebinds internal closures is outside the tested scope.

`PHPC_PIPELINE_TRACE=1` writes `phpc_pipeline start N` on entry and `phpc_pipeline next I` as each zero-based step creates its downstream closure, including the final destination wrapper. A stopped middleware still needs its own continuation because it may save it for later. The trace counts pipeline closures only.

### Route matching

Use `--laravel-http=routes` alone or append `,routes` to an HTTP option list. This generates PHP for Zend. It checks the source hashes for Laravel and the relevant Symfony Routing and HttpFoundation 8.2.1 classes. It works with ordinary and compiled route collections. It does not generate a route cache.

For lists of at least eight routes, the generated code decodes the path once and skips warmed routes whose current URI regex rejects it. This requires the exact collection and request classes, the standard URI validator first and the exact Route and CompiledRoute classes. It stops filtering at the first possible hit or unsupported route. Laravel checks that candidate and every remaining route normally, including checking the matching regex again. This preserves order, fallback priority, domain and scheme rules and changes made by validators. A failed PCRE call ends filtering without repeating the failed match. Warnings from that call can point to the generated collection code.

Ordinary method lookups avoid an array union when no domain routes exist for the method. Compiled collections use a loop to rebuild the method map with live domain and URI keys and the same precedence for dynamic routes. Symfony continues to handle compiled hits. There is no cross-request cache of matches, parameters or errors. Explicit and implicit bindings, reporting and rendering still run through Laravel.

`PHPC_ROUTE_TRACE=1` writes `phpc_route scan N` when filtering starts. N is the size of the candidate list. Alternate method scans can produce multiple lines per request. See the [mixed route benchmark](../../benchmarks/reports/laravel-routes/) for phase timings, limitations and standalone reproduction.

### HTTP headers

Use `--laravel-http=wire` alone or append `,wire` to an HTTP option list. The compiler verifies the original Symfony HttpFoundation 8.2.1 ServerBag, HeaderBag and ResponseHeaderBag sources and changes the staged ServerBag and HeaderBag. This works with reusable builds and packaged VM modules.

* ServerBag extracts string-valued HTTP entries from the server map. Authorization inputs, special content fields and unusual keys take the original PHP path. Request URI parsing, query decoding and factory dispatch remain in Symfony.
* A fresh, exact HeaderBag can normalize ordinary string keys and values directly. It preserves replacement order for names that normalize to the same key. Cache-Control parsing stays in PHP.
* For exact HeaderBag and ResponseHeaderBag objects, Symfony still gathers the fields, invokes cookie conversions and sorts the keys. A native helper formats the resulting string values using the same title case, padding and CRLF bytes. If it declines, PHP continues from the already collected fields. This avoids repeating cookie side effects.

Each helper accepts up to 64 input entries. Names in the fast path start with an ASCII letter and contain only ASCII letters, digits, hyphens and underscores, up to 128 bytes. Response formatting accepts up to 128 lines and 65,536 bytes of combined values. Larger inputs, references in inspected fields, unsupported conversions, subclasses and disabled required builtins use PHP. These helpers assume normal Symfony namespace resolution.

Set `PHPC_WIRE_TRACE=1` for `phpc_wire server`, `phpc_wire map` and `phpc_wire lines` hits. Traces omit field contents. The [transport benchmark](../../benchmarks/reports/laravel-transport/) separates the helpers from worker scheduling and socket costs. This option does not change the transport or start a server.

### Session guard lifetime

Use `--laravel-http=guards` or append `,guards` to an HTTP option list for a persistent worker that forgets guards between requests. The compiler verifies the Laravel AuthManager and SessionGuard sources in addition to the application and container. It rewrites the session driver's request registration in the staged AuthManager. The callback runs in Zend in both reusable and standalone VM builds.

The callback uses a weak reference to the session guard. A live guard still receives the request at its original place in the callback list, even after the manager forgets it. Once the guard has no remaining owner, its callback removes itself on the next request rebind. Other callbacks keep their order. The optimization requires the exact application, manager and session guard classes and an unaliased request binding. Other refresh registrations and custom drivers keep their existing behavior.

**This changes object lifetime.** A forgotten guard and objects it owns can now be collected earlier. Leave the option off if the application depends on the container keeping them alive, including through weak references or destructor timing. The option never clears authentication state on the application's behalf. The worker must still reset guards, the cached `auth.driver`, session attributes, queued cookies, scoped instances and facades as appropriate. Other references can keep guards alive. See [measurements and isolation tests](../../benchmarks/reports/laravel-guards/).

### Callable dispatch and request patterns

Use `--laravel-http=dispatch` or append `,dispatch` to an HTTP option list. This emits guarded PHP for Zend. The exact CallableDispatcher inspects plain reflected parameter types, looks for an existing instance with a direct loop and reaches the original container call for a required, already-loaded class. The normal caller still inserts defaults and runs attribute hooks. Missing classes, attributes, reference and variadic parameters, union and intersection types and dispatcher subclasses retain Laravel's path. No dependency or closure is cached.

On the exact Request class, one positional string pattern goes directly to Str::is after the framework helpers load. The request computes its current decoded path or full URL on every call. Other argument shapes and subclasses retain the Collection path. Set `PHPC_DISPATCH_TRACE=1` to record class dependency checks and single-pattern calls. The [paired study](../../benchmarks/reports/laravel-dispatch/) separates the compiler option from the authentication fixture's directory check.

## State and limits

Keep secrets outside all packaged files. The scanner omits `.env*`, `auth.json`, common key files, root `storage/` and `bootstrap/cache/`, and rejects common authentication sections in root Composer configuration. It cannot detect arbitrary credentials inside PHP source, templates, URLs, Composer metadata or package resources. Audit the discovery output and package from clean inputs. Supply secrets at runtime. Direct application writes to separate private state directories. The [Laravel bootstrap](https://github.com/nWidart/phpc/blob/main/examples/frameworks/laravel/bootstrap/app.php) shows how the fixture does this.

The [macOS launcher](../executable/#macos-launcher) uses an additional private `phpc-project-<digest>` cache under the temporary directory. Each launch checks ownership, permissions, directory entries and embedded file contents, including nested paths. The launcher checks every existing module against SHA-256 digests embedded in the executable. After one full check, a private seal lets later launches skip rereading files and directories whose inode, size and change time are unchanged. See [cache seals](../../explanation/embedded-runtime/#what-happens-at-launch). It can verify the project and module caches while checking the PHP runtime. If a file changed, a directory became a symlink or an unexpected file appeared, the launcher uses a fresh copy. The existing cache is left alone. All caches are local implementation details and can be removed while the application is stopped. Use a private temporary directory. The launcher does not isolate a malicious process running as the same user.
