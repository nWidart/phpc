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

`phpc_handle_request(callable $handler): bool` is defined only in web executables. Each call handles one request.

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

Run the executable with the same environment as the [Symfony guide](../symfony/). The entry was checked with Symfony 7.4 FrameworkBundle and Runtime in the harness fixture. A request that uses Symfony's native session storage changes `session.*` settings, so the worker retires after it. The fixture declares its routes and services in code. Attribute routes and directory-based service discovery read PHP source at runtime, which a web executable does not ship.

Laravel needs a separate entry and has none yet. Its fresh lifecycle remains the supported path.
