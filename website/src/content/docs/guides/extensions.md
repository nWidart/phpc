---
title: Load PHP extensions
---

phpc runs PHP with `-n`, so extensions enabled in your usual INI files may be missing. Inspect a trusted installation with matching `php-config`.

```sh
phpc extensions
```

Built-in modules are active already. Shared modules passed a load test. For a missing module, check the extension directory. For an incompatible module, read the probe diagnostic and check the PHP version.

## Select modules

For a script that needs PDO SQLite, run

```sh
phpc run --extensions pdo_sqlite script.php
```

phpc loads PDO first. Add `sqlite3` separately if you use that API. Place the comma-separated list immediately after `run`, `discover`, `pack` or the macOS `standalone` command.

To probe another directory, run

```sh
phpc extensions --extension-dir /path/to/modules
```

For directory builds, configure the PHP process that loads the build. For [embedded executables](../executable/), use the embedded toolchain’s extension profile. See [supported shared modules](https://github.com/nWidart/phpc/blob/main/docs/extensions.md).
