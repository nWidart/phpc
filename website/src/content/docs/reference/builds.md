---
title: Build formats
---

| Goal | Command | Destination needs |
| --- | --- | --- |
| Try a script | [run](../../tutorials/first-compile/) | Source and build tools on each run |
| Reuse a directory | [build](../../tutorials/first-compile/#reuse-the-build) | Matching PHP and application files |
| Package a project | [build --composer](../../guides/composer/) | Matching PHP and external app state |
| Distribute Zend bytecode | [pack](../../guides/bundles/) | phpc, matching PHP and OPcache |
| Serve HTTP on macOS or Linux | [build --web](https://github.com/nWidart/phpc/blob/main/docs/web.md) | Compatible system libraries |
| Run one file on macOS or Linux | [standalone --embedded](../../guides/executable/) | Compatible system libraries |
| Run one file on macOS | [standalone](../../guides/executable/#macos-launcher) | Writable, executable temporary space |

## Compatibility

Use PHP 8.3 or 8.4 NTS. The embedded toolchain pins PHP 8.4.29 NTS. Match PHP minor version, OS and CPU architecture for generated extensions.

A script build with no eligible functions produces only `main.php`. Run it directly with PHP. File constants and relative lookups may change when you move a build.

Both standalone formats target CLI entries. Use `build --web` for a single executable that serves PHP over HTTP with one worker. PHP-FPM integration remains unverified.
