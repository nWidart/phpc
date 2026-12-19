---
title: Watch Zend handle overflow
---

In the [first tutorial’s test directory](../first-compile/), save this as `add.php`.

```php
<?php
declare(strict_types=1);

function add(int $a, int $b): int {
    return $a + $b;
}

echo add(40, 2), PHP_EOL;
try {
    echo add(PHP_INT_MAX, 1), PHP_EOL;
} catch (TypeError $error) {
    echo $error->getMessage(), PHP_EOL;
}
```

With the Docker trial image, run both versions.

```sh
docker run --rm --network none -v "$PWD:/app:ro" --entrypoint php nwidart/phpc-trial:v0.2.0 -n add.php
docker run --rm --network none -v "$PWD:/app:ro" -e PHPC_TRACE=1 nwidart/phpc-trial:v0.2.0 run add.php
```

With the phpc SDK, run the second command below. The first command is an optional comparison if you have PHP installed.

```sh
php -n add.php
PHPC_TRACE=1 phpc run add.php
```

Both print `42` and the same return type error. Look for two extra lines on stderr from phpc.

```text
phpc_native_0 native
phpc_native_0 fallback
```

The first sum fits in an integer. The second exceeds PHP’s largest integer. Zend repeats the addition, produces a float and enforces the declared `int` return type.

Change `PHP_INT_MAX` to `41` and run the traced command again. Both calls now report `native` and print `42`.
