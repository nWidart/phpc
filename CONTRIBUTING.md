# Contributing to phpc

Only repository collaborators can open pull requests. Everyone can open an issue to report a bug or propose a change.

## Set up

You need stable Rust, a C compiler, the zlib headers, PHP 8.3 or 8.4 NTS with the matching `php-config`, OPcache, and Composer 2. The `tokenizer` extension must load under `php -n`, which rules out Debian and Ubuntu PHP packages. CI uses the official `php:<version>-cli-bookworm` Docker image.

```sh
git clone https://github.com/nWidart/phpc
cd phpc
cargo build --release --locked
```

## Check your change

Commit subjects are checked on all pull requests and pushes to `main`. Other workflows use the changed files to select checks. Mixed changes run every applicable workflow.

- Compiler and Cargo changes run Rust tests on Linux, PHP compatibility checks and PR benchmarks.
- Tests, examples, compatibility fixtures and benchmark scripts trigger the workflows that use them. Each workflow also checks changes to its own configuration.
- Documentation changes skip compiler tests, SDK builds and benchmarks. Site sources and Markdown reports under `benchmarks/` trigger the [documentation build](website/README.md).

Run these checks locally before pushing code.

```sh
cargo fmt --check
cargo test --locked
```

Some tests need the embedded PHP toolchain and skip without it. To run them, build the toolchain and set `PHPC_EMBED_RUNTIME` as [the toolchain guide](website/src/content/docs/guides/toolchain.md) describes.

If your change affects what PHP code does, run the [PHP compatibility suite](compatibility/README.md):

```sh
python3 compatibility/phpt.py
```

## PHP compatibility CI

Relevant PRs run offline checks on both PHP minors and validate the census
and reporting controls. Add the `full-census` label for a complete upstream
comparison on a relevant PR. The [compatibility guide](compatibility/ci/README.md#when-checks-run)
explains nightly verification, incident recovery and the separate PR and
main results. Releases require a fresh full census at the tag.

## Mac CI

The [macOS workflow](.github/workflows/macos.yml) runs on GitHub-hosted
`macos-15` runners at 02:17 UTC nightly. Use **Actions → macOS → Run workflow**
to check a branch manually. On pull requests it runs only for the listed
launcher, packaging, extension, test and workflow paths. Pushes to `main`
run the applicable Linux checks and leave Mac coverage to the nightly run.

Release tags run the Mac suite before publication. The PHP 8.3 and 8.4
smoke jobs verify the Apple Silicon archive checksum and use the packaged
compiler to build standalone tools. Separate Macs check the relocated tools.

## Rules for compiled code

- A compiled function must give the same result, output and errors as stock PHP. When a check fails at run time, fall back to the original PHP code.
- Add a test for every new pattern the compiler accepts, and for its fallback.
- Keep code that phpc cannot prove safe in Zend.

## Review CI results

Open a PR check and follow the link to its workflow run. Under **Artifacts**,
download the reports for that run. GitHub keeps these for 30 days, including
logs from checks that ran and failed.

- **Benchmarks** – `benchmark-results` includes the comparison log, Markdown
  summary and raw measurements when available. The job summary and same-repository
  PR comment link directly to the download.
- **CI** – `checks-linux` contains formatting and test output.
- **macOS** – `checks-macos` contains test output and `relocation-php-<version>`
  contains the fresh Mac smoke log.
- **PHP compatibility** – `compatibility-php-<version>` includes path-free JSON
  summaries. See the Actions job log for diagnostics.

## Performance changes

Changes to the compiler, benchmark harness or benchmark fixtures run the [PR benchmarks](benchmarks/ci/README.md), which compare your branch with its base. The results appear in the job summary and, for branches in this repository, in a PR comment. Shared runners are noisy, so treat small differences as no change.

For a claim about performance, add or update a page under [benchmarks](benchmarks/README.md). Open it with the same **Result**, **Setup** and **Status** lines as the other pages. State losses as plainly as wins.

## Commits

Follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/).
Write a short imperative subject in the form `type: description` or
`type(scope): description`. Use `feat` for new features and `fix` for bug fixes.
The other accepted types are `docs`, `test`, `perf`, `refactor`, `build`, `ci`,
`style`, `revert`, and `chore`.

- `fix: keep the admission test worker alive until the pool sends EOF`
- `docs(cli): explain how to select the PHP binary`

For breaking changes, put `!` before the colon (e.g. `feat(cli)!: remove the legacy flag`)
or include a `BREAKING CHANGE:` footer explaining the change.

CI checks the first line of every non-merge commit introduced by a pull request
or a push to `main`. To check your branch locally, run
`python3 .github/check_commits.py origin/main HEAD` (substitute your PR base if different).

## Pull requests

- Keep each pull request to one change.
- Update the docs that describe the behavior you changed.

## Publish an SDK release

Push a trusted tag matching the version in Cargo.toml, such as `v0.2.0`. The [release workflow](.github/workflows/release.yml) builds the SDK and compiler for each target. Publishing to crates.io is separate and runs only if the repository variable `PHPC_CRATES_IO_TAG` matches the tag exactly.

After both native trial jobs pass, check out the tag. Sign in to Docker Hub with permission to push `nwidart/phpc-trial`. Use the numeric GitHub Actions run ID of that tag's Release workflow. The [promotion script](docker/publish-trial.sh) uses the GitHub CLI and jq to check the run and load both tested archives. It pushes the architecture tags and the multi-platform tag using your local Docker login.

```sh
bash docker/publish-trial.sh v0.2.0 "$RUN_ID"
```

The workflow publishes the builder and runtime to GHCR. On first publication set both packages to public. The release job checks anonymous pulls, compares the Docker Hub image configurations with the two native archives, runs the trial and tests the web starters before creating the release. If publication or visibility is still pending, finish those steps and rerun the failed release job while the artifacts are available.

The release workflow pins the attached installer to the tag. Once the archives are public, verify their checksums and test an install before updating the repository installer default, [package manager recipes](website/src/content/docs/guides/packages.md#check-the-recipes), the [installation guide](website/src/content/docs/getting-started/install.md) and tutorials. The single-script Docker builder is pinned independently to an already published image digest.

## License

By contributing, you agree that your contributions are licensed under the [MIT license](LICENSE).
