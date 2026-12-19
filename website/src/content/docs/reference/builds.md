---
title: Build formats
---

| Goal | Command | Destination needs |
| --- | --- | --- |
| Try a script | [run](../../tutorials/first-compile/) | Source and build tools on each run |
| Reuse a directory | [build](../commands/) | Matching PHP and application files |
| Package a project | [build --composer](../../guides/composer/) | Matching PHP and external app state |
| Distribute Zend bytecode | [pack](../../guides/bundles/) | phpc, matching PHP and OPcache |
| Preview a Composer app | [serve](../../guides/web/) | Local SDK and installed dependencies |
| Serve HTTP from one file | [build --web](../../tutorials/first-page/) | Compatible system libraries and external app state |
| Serve Laravel with Blade | [build --web --trust-laravel](../../guides/laravel/) | Compatible libraries, application key and writable state |
| Run a Linux container | [Docker starter](../../guides/docker/) | Docker, runtime settings and a state volume |
| Run one file on macOS or Linux | [compile](../../guides/executable/) | Compatible system libraries |
| Run one file on macOS | [standalone](../../guides/executable/#macos-launcher) | Writable, executable temporary space |

## Compatibility

Use PHP 8.3 or 8.4 NTS. The embedded toolchain pins PHP 8.4.29 NTS. Match PHP minor version, OS and CPU architecture for generated extensions.

A script build with no eligible functions produces only `main.php`. Run it directly with PHP. File constants and relative lookups may change when you move a build.

Both standalone formats target CLI entries. A web executable includes its own [Rust HTTP server](../web/) and starts two PHP workers by default. Build for the target OS and architecture. Use a Linux builder for Docker.
