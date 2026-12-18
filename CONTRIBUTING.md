# Contributing to phpc

Thanks for your interest. phpc is an experimental prototype, so open an issue before you start a large change.

## Set up

You need stable Rust, a C compiler, the zlib headers, PHP 8.3 or 8.4 NTS with the matching `php-config`, OPcache, and Composer 2. The `tokenizer` extension must load under `php -n`, which rules out Debian and Ubuntu PHP packages. CI uses the official `php:<version>-cli-bookworm` Docker image.

```sh
git clone https://github.com/nWidart/phpc
cd phpc
cargo build --release --locked
```

## Check your change

Run the same checks as CI. CI runs the tests on Linux arm64 and macOS arm64.

```sh
cargo fmt --check
cargo test --locked
```

Some tests need the embedded PHP toolchain and skip without it. To run them, build the toolchain and set `PHPC_EMBED_RUNTIME` as [the embedded runtime guide](docs/embedded.md) describes.

If your change affects what PHP code does, run the [PHP compatibility suite](compatibility/README.md):

```sh
python3 compatibility/phpt.py
```

## Rules for compiled code

- A compiled function must give the same result, output and errors as stock PHP. When a check fails at run time, fall back to the original PHP code.
- Add a test for every new pattern the compiler accepts, and for its fallback.
- Keep code that phpc cannot prove safe in Zend.

## Performance changes

Each pull request runs the [PR benchmarks](benchmarks/ci/README.md), which compare your branch with its base. The results appear in the job summary and in a PR comment. Shared runners are noisy, so treat small differences as no change.

For a claim about performance, add or update a page under [benchmarks](benchmarks/README.md). Open it with the same **Result**, **Setup** and **Status** lines as the other pages. State losses as plainly as wins.

## Pull requests

- Keep each pull request to one change.
- Write the commit subject as a short sentence in the imperative, for example "Keep the admission test worker alive until the pool sends EOF".
- Update the docs that describe the behavior you changed.

## License

By contributing, you agree that your contributions are licensed under the [MIT license](LICENSE-MIT) and the [Apache License 2.0](LICENSE-APACHE), as described in the [README](README.md#license).
