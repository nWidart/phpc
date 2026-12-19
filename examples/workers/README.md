# Persistent web worker entries

Each entry boots an application once per web worker and handles many requests through `phpc_handle_request()`. Copy one next to the front controller and build it as the web entry. See [Keep a web worker booted](https://nwidart.github.io/phpc/guides/persistent-workers/) for the contract, the checks and what the application must reset.

| Entry | Framework | Checked with |
|---|---|---|
| [symfony.php](symfony.php) | Symfony Runtime applications, including FrameworkBundle kernels | Symfony 7.4 in the [worker harness](../../benchmarks/web/workers/README.md) |
| [laravel.php](laravel.php) | Laravel 13 applications with the skeleton's `public/index.php` | Laravel 13.46 in the [worker harness](../../benchmarks/web/workers/README.md) |
