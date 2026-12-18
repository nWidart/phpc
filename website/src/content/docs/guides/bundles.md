---
title: Pack Zend bytecode
---

Use a bundle when the destination already has phpc, the same PHP CLI build and a shared OPcache module. Only run trusted bundles.

## Check OPcache

```sh
php -n -d zend_extension=opcache -m
```

Look for Zend OPcache. Confirm that the PHP extension directory contains `opcache.so`.

## Pack and run

From the [phpc checkout](https://github.com/nWidart/phpc), choose a new directory and run

```sh
phpc pack examples/demo.php demo.vm
PHPC_TRACE=1 phpc exec demo.vm add
```

Look for `Direct call: 42` and `Dynamic call: 13`. For your own script, list each extra module relative to the entry directory after the output path.

```sh
phpc pack app/main.php app.vm lib/math.php lib/messages.php
```

The default uses virtual paths under `/__phpc__`. Add `--local` after `pack` to keep the original paths, or `--files` to move readable PHP sources and selected assets with the bundle. See [resource selection and integrity checks](https://github.com/nWidart/phpc/blob/main/docs/bundles.md).
