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

A one-line function like `add` runs faster in Zend than through a native call, so phpc normally leaves it there. `PHPC_COST_MODEL=0` compiles it anyway, which lets you watch the fallback. See [scalar entry costs](../../explanation/function-discovery/#scalar-entry-costs).

With the Docker trial image, run both versions.

```sh
docker run --rm --network none -v "$PWD:/app:ro" --entrypoint php nwidart/phpc-trial:v0.2.1 -n add.php
docker run --rm --network none -v "$PWD:/app:ro" -e PHPC_TRACE=1 -e PHPC_COST_MODEL=0 nwidart/phpc-trial:v0.2.1 run add.php
```

With the phpc SDK, run the second command below. The first command is an optional comparison if you have PHP installed.

```sh
php -n add.php
PHPC_TRACE=1 PHPC_COST_MODEL=0 phpc run add.php
```

Both print `42` and the same return type error. Look for two extra lines on stderr from phpc.

```text
phpc_native_0 native
phpc_native_0 fallback
```

The first sum fits in an integer. The second exceeds PHP’s largest integer. Zend repeats the addition, produces a float and enforces the declared `int` return type.

Change `PHP_INT_MAX` to `41` and run the traced command again. Both calls now report `native` and print `42`.
