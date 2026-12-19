---
title: Compile your first script
---

Run a small loop and check that phpc executes it natively. Choose Docker to try it without installing PHP, Rust or a C compiler. Choose the phpc SDK to build a standalone executable.

:::caution
phpc is experimental. Use a new directory without private files.
:::

## Save the script

Save this as `sum.php` in your test directory.

```php
<?php
declare(strict_types=1);

function total(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        $sum += 3 * ($i & 255);
    }
    return $sum;
}

echo total((int) ($argv[1] ?? 1000000)), "\n";
```

## Try it with Docker

With Docker running, build the trial image once from the public repository. The first build downloads the compiler dependencies. Then run the script with the directory mounted read-only and networking disabled.

```sh
docker build -f docker/cli.Dockerfile -t phpc-trial https://github.com/nWidart/phpc.git#main
docker run --rm --network none -v "$PWD:/app:ro" -e PHPC_TRACE=1 phpc-trial run sum.php 4
```

Expect `18` on stdout. The line `phpc_native_0 native` on stderr confirms that the loop ran natively. Try [overflow fallback](../fallback/) with the same image.

## Reuse the build

To create an executable for your computer, [install the phpc SDK](https://github.com/nWidart/phpc/blob/main/docs/sdk.md) on Apple Silicon or Linux amd64/arm64. It supplies PHP and its headers. You need the platform's C toolchain. The Docker trial above can be used independently.

From the directory containing `sum.php`, choose a fresh name for the executable.

```sh
phpc compile sum.php -o sum
PHPC_TRACE=1 ./sum 4
```

Expect the same result and trace. Run `./sum 4` again without compiling or loading any extension by hand. Rebuild after changing the source. The executable includes PHP and needs [compatible system libraries](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#deploy-and-upgrade).

Use `phpc inspect sum.php` to see the function `total` and operation `checked_loop`. Use `PHPC_TRACE=1 phpc run sum.php 4` to compile and run in one step without saving an executable.
