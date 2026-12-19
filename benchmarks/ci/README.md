# Pull request benchmarks

The [Benchmarks workflow](../../.github/workflows/bench.yml) compares the
compiler from a pull request with the compiler from its target branch. It
reports results and never fails on a regression. The job fails only when the
pull request's own benchmark run fails: a build error, a failed harness run
or `failed` set in the harness JSON.

## What runs

The job runs on a GitHub `ubuntu-24.04-arm` runner inside the official
`php:8.4-cli` image. That image is NTS with a matching `php-config`, and has
tokenizer, mbstring and OpenSSL compiled in, so they work under `php -n`.

Base is the target branch commit the pull request merges into. Head is
GitHub's merge commit, so the difference is exactly the pull request. A manual
run compares the selected ref with its merge base on the `base` input
(default `main`), or with its parent when they are equal.

[compare.py](compare.py) builds both compilers in one job, then runs the
pull request's harness scripts and example sources against each through
`PHPC_BINARY`. A harness or example change therefore applies to both sides.
When `CARGO_TARGET_DIR` is set, as in CI, each side builds into its own
`base` or `head` subdirectory. Cargo leaves the checkout path out of its
fingerprint, so one shared directory would reuse the base binary for head.
The reports record each compiler's SHA-256, and the summary warns when both
sides are byte-identical. Before #378, every comparison reused the base
compiler, so earlier comments show only harness and fixture changes.
Runs alternate base, head, head, base and so on, four rounds per suite by
default.

1. Microbenchmarks: [run.py](../run.py) arithmetic and dynamic fixtures,
   cold launches and warm batches under plain PHP, OPcache and tracing JIT.
2. Checkout batches: [batch.py](../checkout/batch.py) with 1, 1,000 and 10,000
   orders for the stock, pricing, decoder and native variants, plain and JIT.
3. Laravel warm requests: [compare.py](../laravel/compare.py) with stock PHP,
   a `phpc build --composer` control and a `--laravel-http` build, 500 warm
   requests per process. Fixtures come from
   [setup.sh](../../examples/frameworks/setup.sh).

The arithmetic wrappers and both Laravel builds set `PHPC_COST_MODEL=0`.
Their one-line wrappers measure the native entry or prove that the extension
loaded, and the default
[cost rule](https://nwidart.github.io/phpc/explanation/function-discovery/#scalar-entry-costs)
would leave them in Zend. Compilers older than that default select them
anyway. The dynamic fixture and checkout batches use default settings, so
their rows show what the default selects.

Standalone, `--composer-vm`, Go and Rust variants are left out. The standalone
launcher and compiled vendor modules are macOS-only, and the peers need extra
toolchains.

## Reviewing a pull request

On same-repository pull requests, open **Artifacts → Benchmark-results**.
Search or filter by verdict, sort within a suite by clicking a heading and
expand a case to inspect individual samples. Median bars share a scale only
within each row. The report uses the same comparison and drift checks as
the comment. GitHub associates it with the PR head even though the harness
tests the merge commit. Later runs update the same artifact.

If the tab is hidden, enable [Pull Request Artifacts](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/adding-artifacts-to-a-pull-request)
in GitHub Feature Preview. The job summary and downloads remain available.

## Reading the comment

The workflow writes the summary to the job page and uploads `base.json`,
`head.json`, `comparison.json`, `summary.md` and every raw harness report
under `raw/` as the `benchmark-results` artifact. For pull requests from this
repository it also posts or updates one comment. Both the job summary and
comment link to the artifact, which includes `compare.log` even if the
comparison stops before writing its reports. Downloads expire after 30 days.
Fork pull requests get only
the job summary and artifact, because their token cannot write comments.

Each row merges the samples from all rounds. Times are per launch for cold
and checkout rows, per batch for warm microbenchmark rows and per request for
Laravel rows. Lower is better.

- `Head/base` divides the head median by the base median, and `Change` shows
  the same as a percentage.
- `Noise band` is the larger of 5% and the interquartile range divided by the
  median on either side. Changes within it read `no significant change`.
- `head only` means the base compiler could not run that case, for example
  because it predates the feature. The warnings above each table give the
  reason.
- `stock` rows run the same PHP on both sides. When one of them is flagged,
  the suite heading carries a drift warning: the runner changed speed during
  the run, so discount the other flags in that suite.

Shared runners are noisy, and Linux numbers are not comparable with the macOS
results elsewhere in `benchmarks/`. Confirm a suspected change locally on an
idle machine with the suite's own runner and more rounds.

## Run it locally

Use the [benchmark toolchain](../README.md) and Composer 2. Each side is a
checkout directory, built with `cargo build --release --locked`, or a prebuilt
`phpc` executable.

```sh
git worktree add --detach /tmp/phpc-base "$(git merge-base HEAD main)"
python3 benchmarks/ci/compare.py --base /tmp/phpc-base --head . --out /tmp/phpc-bench
# Smoke test with tiny sizes and two suites
python3 benchmarks/ci/compare.py --base /tmp/phpc-base --head . --out /tmp/phpc-bench \
    --suites micro checkout --rounds 2 --quick
```

Pass `--laravel-fixtures DIR` to reuse an existing `setup.sh` output instead
of installing Laravel again. The script prints the Markdown summary and exits
nonzero only when a head run fails.
