---
title: Serve your first page
description: Build one executable that renders PHP and serves a stylesheet from any directory.
---

We'll build a page, put the executable in a separate directory and open it in a browser. You'll need the [phpc SDK and a C toolchain](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#choose-a-target) on Apple Silicon or Linux amd64 or arm64. The SDK includes PHP and the Rust HTTP server.

## Check the SDK

If you already have the SDK, skip to `phpc doctor`. Otherwise, download and review the [current installer](https://github.com/nWidart/phpc/blob/main/install-sdk.sh), then run these commands from the download directory. This installer uses curl to fetch the public SDK without a GitHub account.

```sh
sh install-sdk.sh --tag v0.2.0
export PATH="$HOME/.local/bin:$PATH"
```

Run `phpc doctor`. Look for both `OK  phpc run` and `OK  phpc compile`. If the second check says `SKIP`, [install the full SDK](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#download-and-verify) before continuing.

## Build the page

Start in a new, empty directory. Put the page and its stylesheet in `public/` and create a separate directory for the executable.

```sh
mkdir public live
printf '%s\n' '<link rel="stylesheet" href="/app.css"><?php echo "Hello from PHP";' > public/index.php
printf '%s\n' 'body { color: teal }' > public/app.css
phpc build --web -o live/site
```

Look for `Built web executable live/site`. This page needs no native functions. The embedded PHP engine can render it as written.

## Run the executable

```sh
cd live
./site
```

Wait for `Listening on http://127.0.0.1:8000`. Open [the greeting](http://127.0.0.1:8000/hello). You should see **Hello from PHP** in teal.

In a second terminal, check the two requests separately.

```sh
curl -i http://127.0.0.1:8000/hello
curl -i http://127.0.0.1:8000/app.css
```

Both return HTTP 200. PHP handles `/hello` through `public/index.php`. Rust returns the packaged stylesheet directly with a `text/css` content type. The `live/` directory only needs `site`.

Press Ctrl-C in the first terminal. Next, [preview an existing Composer app](../../guides/web/), [serve Laravel](../../guides/laravel/) or [build with Docker](../../guides/docker/).
