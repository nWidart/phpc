---
title: Keep a web worker booted
description: Opt in to booting the application once per worker and handling many requests, with checks that fall back to a fresh boot.
---

By default every request to a [web executable](../web/) runs a fresh PHP request lifecycle, so the application boots again for each exchange. A persistent entry boots the application once and then handles many requests in the same worker. This is opt-in and experimental. Ordinary entries keep the fresh lifecycle. No speed claim is made yet. Use the [worker harness](https://github.com/nWidart/phpc/blob/main/benchmarks/web/workers/README.md) to check and time your own application.

## Write a persistent entry

A persistent entry is a PHP script built as the web entry. It boots the application, then calls `phpc_handle_request()` in a loop.

```php
<?php
require __DIR__.'/../vendor/autoload.php';
$app = boot_application();

$handler = static function () use ($app): void {
    // Read the request from the superglobals and send the response,
    // exactly as the ordinary front controller does.
    $app->handle();
};

while (phpc_handle_request($handler)) {
}
```

`phpc_handle_request(callable $handler, array $settings = []): bool` is defined only in web executables. Each call handles one request. `$settings` lists INI settings that the worker may keep, as described in [listed settings](#listed-settings).

1. Before the first call the script runs once, inside the first request. Do not read request data or produce output there. The first call throws `Error` if output or headers were already sent.
2. Each call fills `$_GET`, `$_POST`, `$_COOKIE`, `$_FILES`, `$_SERVER`, `$_ENV`, `$_REQUEST` and `php://input` for the next request. It then calls the handler without arguments and ignores its return value.
3. After the handler returns, the worker runs the shutdown functions registered during the request, flushes output buffers, sends headers, writes and closes the session and completes the response. It then deletes uploaded files, clears headers, the status code, the last error and the superglobals, and restores the working directory.
4. The call returns `true` when the worker is ready for another request and `false` when the script should end.

Return from the script promptly after `false`. Output between calls goes to the log, never to a client. A call from inside the handler throws `Error`.

## What the worker checks

The worker cannot restore every kind of state. After each handler it compares the following with their values when the first call began.

- global variables, including the script's own top-level variables
- error and exception handlers
- INI settings, including changes from `ini_set()`, `set_time_limit()` and session configuration
- the locale
- open `php://input` streams

If any of these changed, or a pending exception, `exit` or fatal error ended the handler, the worker **retires its lifecycle**. It leaves that response to ordinary request shutdown, which finishes it the same way as in a fresh lifecycle. The next request then boots the application again. The supervisor never resends a request to another handler. If the transport fails, the process exits and the supervisor replaces it.

### Listed settings

A fresh lifecycle restores every INI setting when the request ends. The worker cannot do that, because a long-lived object may depend on a value set once. For example, Symfony's native file session handler sets `session.save_path` when it is created and never again. By default any changed setting therefore retires the worker.

Pass the names of settings that the application sets to the same value before every use as `$settings`. For each listed setting, the worker keeps the first new value that a request leaves and makes it part of the lifecycle's state. A later request that leaves the same value keeps the worker. A later request that leaves a different value retires it. Unlisted settings retire the worker on any change.

A listed setting keeps its value into later requests, where a fresh lifecycle would start from the configured value. List a setting only if every request that reads it sets it first. Do not list a setting that only some requests change, such as a value that depends on the request.

Keep loop state inside the handler's closure, not in global variables. A `for` loop counter in the script, for example, retires the worker after every request.

## What the application must reset

Static properties, singletons and objects created at boot persist across requests. The worker does not detect changes to them. The application or its entry must reset such state between requests. For example, a counter in a static property keeps increasing within one worker.

Use `--max-requests` on the [executable](../../reference/web/#executable-options) to replace a process after a fixed number of requests and bound slow leaks.

## Run a Symfony application

Copy [the Symfony entry](https://github.com/nWidart/phpc/blob/main/examples/workers/symfony.php) next to the front controller as `public/worker.php`. It boots the application as `vendor/autoload_runtime.php` does for `public/index.php` and replays the runtime's `$_SERVER` and `$_ENV` changes for every request. Symfony's kernel resets services tagged `kernel.reset` between requests. If `composer.json` sets `extra.runtime` options, add them to the entry.

```sh
cp ../phpc/examples/workers/symfony.php public/worker.php
phpc build --web --composer public/worker.php -o ../site
```

Run the executable with the same environment as the [Symfony guide](../symfony/). The entry was checked with Symfony 7.4 FrameworkBundle and Runtime in the harness fixture. Symfony's native session storage changes `session.*` settings during each request that uses the session. The entry lists the ones that Symfony's defaults set. Add any other option that your `framework.session` configuration sets. With `cookie_secure: auto`, a secure request also sets `session.cookie_secure`, and the worker retires after it. The fixture declares its routes and services in code. Attribute routes and directory-based service discovery read PHP source at runtime, which a web executable does not ship.

## Run a Laravel application

Copy [the Laravel entry](https://github.com/nWidart/phpc/blob/main/examples/workers/laravel.php) next to the front controller as `public/worker.php`. Then follow the [Laravel guide](../laravel/) with that file as the entry. A trusted Laravel build accepts any PHP file directly in `public/` as the entry and prepares Blade and the state directory as usual.

```sh
cp ../phpc/examples/workers/laravel.php public/worker.php
phpc audit --laravel public/worker.php
phpc build --web --trust-laravel public/worker.php -o ../site
```

The audit reports `public/worker.php:65 unresolved include expression` for the same optional maintenance file as `public/index.php`. The entry boots the application before the first request. Service providers see a placeholder request for `app.url`, as in Laravel Octane, instead of the first client's request. Each request then runs exactly as `Application::handleRequest()` does in `public/index.php`. After `terminate()` the entry resets the framework state that belongs to one request.

| Reset | Why |
|---|---|
| Each session store is emptied and gets a new ID | The shared store merges the next client's stored session into its current attributes. A new ID also resets the database handler's record of an existing row. |
| Auth guards and `auth.driver` are forgotten | A guard caches the authenticated user and the request. |
| Queued cookies are flushed | They would be added to the next response. |
| View shared data returns to its value after boot | `ShareErrorsFromSession` shares one client's validation errors. |
| The URL generator's forced root, forced scheme and default parameters return to their values after boot | Middleware may set them per request, for example with `URL::defaults()`. `Kernel::handle()` already gives the generator each new request. |
| Vite's preloaded assets are flushed | They become the next response's `Link` header. |
| Array cache stores are flushed | A fresh lifecycle starts them empty, for example for the rate limiter. |
| Database connections forget that they wrote | A write makes later reads use the write connection. |
| `once()` results, scoped container instances and resolved facade instances are cleared | Laravel scopes these to one request. Facades would otherwise keep instances forgotten above. |

Some changes cannot be undone safely, because long-lived objects may already depend on them. After such a request the entry completes the response and ends the lifecycle, so the next request boots the application again:

- changed configuration, including `App::setLocale()` and a request authenticated through a guard other than the default one
- a translator locale that no longer matches `app.locale`
- a database transaction left open, which a fresh lifecycle rolls back
- a reset that throws

The [worker harness](https://github.com/nWidart/phpc/blob/main/benchmarks/web/workers/README.md) compared this entry with `public/index.php` on Laravel 13.46 using database and file sessions. The requests use two cookie jars and cover sessions, login and logout, validation errors and flash data, queued cookies, view shared data, URL defaults, an upload, 403, 404 and exception pages in HTML and JSON, a locale change and an open transaction.

The entry does not reset state that the application or its packages keep elsewhere. Check your own providers and middleware for:

- static properties and singletons that hold request data
- event listeners, routes or view composers registered during a request
- providers that read the request while they boot
- log context added with `Log::withContext()`. Use the `Context` facade for request data, which is scoped and cleared.
- the `array` session driver, which keeps its data for the life of the worker
- `Route::current()` in global middleware, which returns the previous request's route until the router matches the new request

Packages such as Livewire, Inertia, Scout and Socialite keep their own request state. Octane resets it with its own listeners. This entry does not.
