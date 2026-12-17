# Composer application builds

Use a trusted Composer 2 project with a completed installation and the default `vendor/` layout. Use a clean production install with `--no-dev`. An optimized class map makes missing files easier to diagnose. For a working example see [Symfony Console and Laravel](../examples/frameworks/README.md).

~~~sh
target/release/phpc discover path/to/console.php
target/release/phpc build --composer path/to/console.php target/my-project
php -n -d "extension=$PWD/target/my-project/native.so" target/my-project/app/console.php quote
target/release/phpc standalone --composer path/to/console.php target/my-console
PHPC_TRACE=1 ./target/my-console quote
~~~

Both builds require a fresh output name. The directory build contains a generated extension, its C source and an `app/` tree with paths relative to the project root. Use the same PHP build to run it. The standalone embeds that tree, the extension and the macOS PHP runtime. The launcher passes the caller's working directory and arguments through to the entry.

## Discovery

The entry may be nested or extensionless. The nearest enclosing `composer.json` determines the project root. `discover` prints the relative entry, sorted package and file lists and warnings as JSON. Discovery reads Composer data and tokenizes application files without invoking the autoloader or evaluating project code.

- The scanner checks required packages against installed names, replacements and providers in `vendor/composer/installed.json`. It includes complete installed package directories, including transitive dependencies and their resources. This conservative policy includes installed optional or development packages too. Composer remains responsible for version selection and lock consistency.
- It collects Composer's generated loader files, checks conventional generated file and class maps, and follows root PSR-4, PSR-0, class map and files declarations. It follows simple literal includes rooted at `__DIR__` or `dirname(__DIR__)`. It includes PHP files under `app`, `bootstrap`, `routes`, `config` and `resources/views`, plus `lang` and `resources/lang` resources.
- Missing packages, missing mapped files, unsupported install paths, linked inputs and missing recognized includes fail discovery. Dynamic application includes, unrecognized generated mappings and missing PHP extensions produce diagnostics. Inspect the warnings before shipping. Directory roots must be named subdirectories. Root-wide mappings, class map globs and alternate vendor directories are unsupported.
- Discovery cannot prove that arbitrary PHP code will find every runtime resource. It does not interpret framework configuration, inspect dynamic reads in vendor code, chase plugins outside the installed tree or infer arbitrary application assets. Exercise each needed path after removing the source tree.

## Native dispatch and filesystem behavior

The compiler analyzes strict application files independently in sorted order. One extension supplies numbered helpers for all of them. The build log maps helper numbers to file, line and qualified name. The compiler remaps JSON decoder and consumer references as it combines files. It does not inline across files. The original autoloader, dependency injection container and PHP method lookup choose the call target at runtime. Checked arithmetic runs inside eligible methods and falls back to the original body on overflow. Set `PHPC_TRACE=1` to see actual dispatch.

Composer mode stores **readable PHP source** for Zend, including the rewritten application methods. This allows physical file checks, directory iteration, reflection, Composer path resolution and Blade template reads. Paths point into the relocated tree. Use the separate [explicit VM mode](bundles.md) for compiled Zend modules and virtual paths. Composer mode does not produce portable bytecode, compile all vendor code to native instructions or hide application source.

## State and limits

Keep secrets outside all packaged files. The scanner omits `.env*`, `auth.json`, common key files, root `storage/` and `bootstrap/cache/`, and rejects common authentication sections in root Composer configuration. It cannot detect arbitrary credentials inside PHP source, templates, URLs, Composer metadata or package resources. Audit the discovery output and package from clean inputs. Supply secrets at runtime. Direct application writes to separate private state directories. The [Laravel bootstrap](../examples/frameworks/laravel/bootstrap/app.php) shows how the fixture does this.

The [macOS launcher](standalone.md) uses an additional private `phpc-project-<digest>` cache under the temporary directory. Each launch checks ownership, permissions, directory entries and embedded file contents, including nested paths. If a file changed, a directory became a symlink or an unexpected file appeared, the launcher uses a fresh copy. The existing cache is left alone. All caches are local implementation details and can be removed while the application is stopped. Use a private temporary directory. The launcher does not isolate a malicious process running as the same user.
