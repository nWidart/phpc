# Continuous PHP compatibility checks

## When checks run

The [PHP compatibility workflow](../../.github/workflows/compatibility.yml) runs
the PHP 8.3 and 8.4 offline matrix and fast census, ledger and report controls
on relevant pull requests and pushes to `main`. New pushes cancel obsolete
PR runs. The separate [macOS workflow](../../CONTRIBUTING.md#mac-ci) checks
standalone builds and relocation on selected PRs, nightly and before release.

- By default, relevant PRs also run [targeted upstream checks](targeted.md)
  against the tested merge. Compiler, test, compatibility and workflow changes
  can trigger this job. Shared or unknown inputs within the workflow paths
  sample every registered selection. New shard pins await registration.
  Download `compatibility-php-targeted` for selections, exclusions, confirmed
  mode executions and timing against the ten-minute job goal. The PR report
  keeps these partial results separate from certified main coverage.
- A PR that changes the [second-batch Linux probe](second-batches.md) runs
  its offline controls in a separate workflow. Since #470 all twelve second
  batches are registered, so the probe itself reports `registered` and
  measures nothing. The full census measures those 1,507 paths instead.
- Add the `full-census` label to a PR matching the compatibility workflow paths
  to require the [full Linux census](../../.github/workflows/census.yml) for
  that run and subsequent pushes in place of the targeted sample. Remove it
  before the next push to return to the default checks. Other labels do not
  request a new comparison.
- Use **Actions → PHP compatibility → Run workflow** on a branch to run
  offline checks, controls and the full census without opening a PR.
- The [nightly workflow](../../.github/workflows/nightly-census.yml) checks
  `main` at 01:43 UTC. It skips an unchanged revision with a retained, successful
  main certificate. Missing, expired or unreadable history forces a fresh run.
  **Actions → Nightly PHP census → Run workflow** forces a run even when
  unchanged. Only main runs update the reference result and incident tracker.
- Nightly failure opens or updates a tracking issue with the failed run and
  candidate changes since the last verified revision, when known. Inspect the
  failed job to distinguish infrastructure problems from behavior changes.
  After a fix, rerun the nightly workflow on main to verify recovery and
  close the issue. Release tags require a clear tracker and a fresh full census
  of the tag before any images, release downloads or crates can be published.

Both paths use the same release census. Certification checks the revision,
SDK, expected test ownership, exact set of registered paths, mode outcomes
and totals. Download `compatibility-php-census` for the path-level results
and `verified-php-census` for a successful summary. Both expire after 30 days.

Each offline job runs in the official `php:<minor>-cli-bookworm` image on `ubuntu-24.04-arm`. That image builds the tokenizer into the CLI and ships a matching `php-config` and shared OPcache. Distribution packages load the tokenizer from an ini file, so `php -n` lacks it. The job installs a C compiler, zlib headers, Python, Composer 2 and stable Rust, and fetches the
locked Rust dependencies before running the offline check. The jobs use a
read-only repository token, disable persisted checkout credentials and have
no upstream checkout, shared cache or secrets configured.

## Reviewing a pull request

On same-repository pull requests, open **Artifacts → PHP-compatibility**.
The [publisher](../../.github/workflows/report.yml) updates the report for the
PR head when the requested checks finish. The tested revision is the
checked-out merge commit. The report distinguishes a deliberately skipped
full run from a requested run that failed to produce results.

The PR section shows [release census](../census/README.md) results only
when requested. A separate reference shows the last available successful
nightly main score with its revision, timestamp and run ID. A missing
reference stays unavailable. No past result counts toward the current PR.

- **Verified coverage** counts strict matches over all 21,720 PHPT paths
  in PHP 8.4.29. The percentage measures verified tests, not language features.
- **Tested agreement** uses only paths that completed the comparisons.
  Matching the upstream expectation while differing from stock still costs a match.
- Shared paths count once under the first registered selection. Expand the
  exceptions to inspect differences, incomplete attempts and unexpected outcomes.
  A missing census is shown as unavailable. Offline totals never replace it.

The **offline checks** section counts local suite executions. For example,
156/156 on PHP 8.3 and 161/161 on PHP 8.4 describe the same matrix with
five expected skips on the older minor. Each unexpected
case (including a dropped test) and each failed standalone or helper check
counts as one regression. Passed / applicable counts raw PHPT passes among
reported cases, excluding controls and confirmed expected skips. Each suite
counts separately. A failed helper cannot confirm individual skips or
intentional failures. Missing reports and gate errors show dashes.

Expand **Parity by test and suite** to compare raw results across PHP versions.
This covers recorded PHPT cases only, excluding controls. A dash means no
result was recorded. The table does not measure native compilation coverage
or untested PHP features. Search and filters apply only to the suite tables.

Filter by gate verdict,
sort by column or expand a suite and case to read the recorded verdict and
execution modes. The reference details show dependency versions, the compiler
binary hash and the checked-out GitHub Actions revision (the merge commit
for pull requests).
Raw PHPT failures include intentional controls. The gate checks reviewed
expectations, so a regression means an unexpected result against those
expectations. CI does not run the base branch for this check.

Forks keep the workflow downloads. If the tab is hidden, enable
[Pull Request Artifacts](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/adding-artifacts-to-a-pull-request)
in GitHub Feature Preview.

## Reproduce the release census

See [Distributed PHP release census](distributed.md) for the reusable
workflow, cache policy, worker limits and verification steps.

Use an isolated arm64 Docker host, Python 3.9+ and Git with `--no-lazy-fetch`.
From the repository root, build a reviewed commit with the pinned Linux
SDK recipe. The build and checkout need network access. The test containers
run without networking, privileges or writable host mounts.

~~~sh
set -eo pipefail
out=$(mktemp -d)
git archive HEAD Cargo.toml Cargo.lock src experiments/embedded examples/demo.php compatibility \
  examples/templates examples/frameworks/laravel/bootstrap/compiled-views.php |
  docker build --target census --file experiments/embedded/linux.Dockerfile --tag phpc-census -
git clone --quiet --depth=1 --branch php-8.4.29 https://github.com/php/php-src.git "$out/php-src"
python3 -B compatibility/ci/reviewed.py "$out/php-src" "$(git rev-parse HEAD)" "$out/census.json"
~~~

The [single-host runner](reviewed.py) verifies the tag, complete inventory, registered
manifests and staged test bytes. It stages a `FILE_EXTERNAL` source only for a
[reviewed entry](../census/README.md#register-a-reviewed-selection), after
checking both the release blob and the checkout bytes against its pinned hash.
It runs only the registered selections with
the full SDK baseline in run, VM and embedded modes. Two selections can run
concurrently. The runner queues larger selections first by path count, using
registration order to break ties. The importer always reads reports in
registration order so scheduling cannot change ownership of shared paths.

The [Linux workflow](../../.github/workflows/census.yml) builds one image
and distributes the full registry across up to six arm64 runners. Each runs
two selections at a time with the same per-test timeouts and container limits
as the single-host command. CI uses recent selection timings when available
and falls back to path counts. The merge job verifies every assignment and
reconstructs the public report in registration order. A separate
[certification job](certify.py) downloads the report and checks the revision,
registered paths, owners, exceptions and totals before issuing `verified.json`.

To compare with a hosted run, use the same checked-out revision. Download
the run's `census-image-<attempt>` artifact within one day, verify the archive
SHA-256 against the build output and load it with
`zstd -dc image.tar.zst | docker load` in place of the local build. Compare
the resulting `census.json` with the hosted artifact, including fingerprints.

Registration in the [census policy](../census/evidence.py)
automatically expands CI. The [72 selections](../census/README.md#registered-second-batches)
submit 9,588 rows covering 9,580 distinct paths. Upstream owns all eight
cases shared with stdlib. The result
depends on the tested build. Each submission must cover its complete selection
with the same compiler, revision and SDK identity. Keep this Linux result
separate from frozen macOS measurements and the manual x86-64 extension job.

Only sanitized counts, identities, relative test names and outcomes enter
`compatibility-php-census/census.json`. New differences, missing cases,
unapproved rejections and changed failure shapes fail CI. The runner permits
specific reviewed output differences only with matching expectations, and
specific compile errors only with a matching stock pack diagnostic and
identical pack and link previews. Neither receives strict credit. Link
previews alone cannot prove full diagnostic equivalence. For the 37
class and BCMath rejections the gate also checks the filename and line.
For the two corresponding filename dumps it checks both previews for the same
change from the staged byte count to the virtual count. See the
[offline controls](../census/README.md#focused-checks-on-the-six-additions)
for the full comparisons.

The next fourteen selections add 36 reviewed pack and link failures.
Both previews must match the specific diagnostic, kind, staged filename,
line and exit status, with empty stderr. For the nine additional dump
differences both targets must show the same change in printed byte count
for the reviewed filename, closure name or method description. The gate
checks the Linux staging directory length and the virtual byte count.
The previews can truncate a method description before its filename.
They cannot establish equality beyond the preview. Review the individual
case before changing an exception.

The latest fifteen selections add 213 cases with matching stock pack
diagnostics and link failures. The two diagnostics that mention the
filename twice must use the same staged path in both locations. Two
closure dumps include both the closure name and the filename length
in the Linux preview. The gate checks both byte counts. One valid PHP
script, [ns_080](https://github.com/nWidart/phpc/issues/298), only
echoes a literal before `__halt_compiler()`. Since
[#340](https://github.com/nWidart/phpc/pull/340) source-free builds omit
its payload, so the gate requires a strict pass. The old blanket payload
refusal now fails the gate.

The 19 scope selections add 153 incomplete comparisons, 33 path-length
differences and 11 cases that never run:

- For 147 stock compile diagnostics, both previews must match the kind,
  message, staged filename and line. The driver keeps 300 bytes per stream.
  Four long messages end inside the staged filename, so the gate checks
  every byte up to that cut. One heredoc diagnostic has no active file and
  must match exactly.
- Five valid scripts are not UTF-8. Both targets must refuse each at its
  reviewed byte index after a successful stock and run comparison.
- `ext/simplexml/tests/012.phpt` reads a variable before its halt. Both
  targets must give the #340 refusal with the staged path, the token `$xml`
  and line 3.
- The 33 expectation-only cases print the staged path or a value built from
  it with a different length or trace truncation. Both targets must report
  the same preview with the reviewed stock exit.
- Seven cases set INI outside the runtime profile and stay `unsupported`.
  Four SKIPIF checks depend on platform libraries. Each must report its
  reviewed reason, or pass strictly if the Linux libraries let it run.
  Neither earns credit. Merge and certification accept only these reviewed
  paths with their reviewed outcome and no executed mode.

The twelve [second batches](../census/README.md#registered-second-batches),
registered since #470, add 1,507 cases. Their reviewed exceptions are bound
to the Linux SDK and to exact digests:

- The 20 [known Linux comparison failures](../census/README.md#known-linux-comparison-failures)
  stay `comparison_failure` with zero credit. The gate stops treating them
  as unexpected only when all four complete transcript digests equal the
  reviewed Linux pins.
- The 257 [reviewed second-batch refusals](../census/README.md#reviewed-second-batch-refusals)
  stay `harness_error` with no executed target and zero credit. The gate
  stops treating them as unexpected only when the stock and run digests
  equal the reviewed Linux pins and the driver found both the pack and the
  link output equal to stock.
- [28 second-batch expectation-only comparisons](../census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases)
  stay `expectation_only` with zero credit. The gate stops treating them as
  unexpected only when the stock exit status and all four complete
  transcript digests equal the reviewed Linux pins. For the five
  [truncated traces](../census/README.md#truncated-traces), stock and run
  are bound by the driver's trace digests instead. Three second-batch skips
  and one unsupported case join the
  unexecuted cases above with their exact reasons, accepted only on the
  Linux SDK.
- The reviewed upstream XFAIL in `spl-extra-2` stays `xfail` and the three
  unseeded transcripts in `core-extensions-2` stay `diagnostic_only`, both
  without credit.

All of these remain incomplete or failed comparisons with zero credit.
The local macOS evidence predates #340, so it recorded both payload cases
with the old refusal. Expect those two rows to differ on Linux.

## Reproduce the matrix

Use Python 3.9+, Rust with edition 2024 support, a C compiler and the
[VM prerequisites](https://nwidart.github.io/phpc/guides/bundles/). Cache dependencies once with
`cargo fetch --locked` if needed. From the repository root with both
Homebrew versions installed on macOS, run the jobs in sequence.

~~~sh
for minor in 8.3 8.4; do
    PATH="$(brew --prefix php@$minor)/bin:$PATH" \
        python3 -B compatibility/ci/run.py "$minor" --jobs 2 || exit 1
done
~~~

On Linux, use the same `php:<minor>-cli-bookworm` image and install step as the workflow.

For one installation already on PATH, use
`python3 -B compatibility/ci/run.py 8.4`. The default is one PHPT worker.
The maximum is two. The language driver enforces a 30-second deadline per subprocess.
The check verifies the requested minor, exact `php-config --version` and
identity of `php-config --php-binary` with the running CLI. It checks tokenizer
and OPcache, builds the release compiler offline with the lockfile, runs
the [runtime audit controls](../runtime/test_audit.py), [runtime probe controls](../runtime/test_probe.py),
[driver controls](../test_phpt.py), [CI tests](test_ci.py),
[application runner controls](../applications/test_runner.py) and
[profile controls](../profiles/test_profiles.py), then runs
the [PHPT driver](../phpt.py) and [standard library helper](../stdlib/README.md).
The helper uses one worker and a 45-second deadline per subprocess.

| Report | Required outcome |
| --- | --- |
| `relocatable.json` | All [listed fixtures](fixtures.txt) pass run and VM, except the PHP 8.3 property-hook skip |
| `local.json` | Same requirements with original paths and files present |
| `moved.json` | All language fixtures after removing the input tree and relocating the bundle, with the same PHP 8.3 skip |
| `files.json` | The moved file-backed bundle passes relocation, the three [filename and source checks](../files/README.md) and the missing server fields check under `variables_order=GPC` |
| `local-paths.json` | Exception and reflection filenames and readable source match with the original files present |
| `includes.json` and `local-includes.json` | Moved and local bundles defer compilation, catch or skip the invalid include and execute finally. The skipped branch exits 19 |
| `controls.json` | Exactly three intentional failures as described below |
| `safe-payload.json` | The [literal output control](../controls/payload-safe.phpt) passes run and VM with stock exit 0 |
| `stdlib.json` | All 25 originals pass except the expected PHP 8.3 array search skip |
| `stdlib-moved.json` | Same fixtures and skip after moving the bundle |
| `stdlib-controls.json` | The stock expectation mismatch and matching compile rejection are both detected |
| `extension-cases.json` | Six [pinned extension fixtures](../extensions/PHPT.md#reviewed-offline-fixtures) match the host CLI in run and VM |

The same command runs the [offline application fixture](../applications/README.md)
including a modified asset, and the [Rust extension tests](https://nwidart.github.io/phpc/guides/extensions/)
against the selected PHP. Platform-specific extension checks depend on the
modules installed. The macOS shared module checks require a separate `intl.so`.
The VM and standalone Rust integration tests run in the same gate.
The profile controls exercise the real CGI and debugger loaders when
the corresponding PHP binaries are available. They use original scripts
and require no upstream files.
The optional upstream PHP and Composer suites remain separate from this job.

The gate checks test identities and stock exits, including 17 for shutdown
and 255 for runtime diagnostics and the fixed memory limit. Review changes to the fixture list when
adding or removing cases. A new skip, unsupported case, missing selection
or failed comparison fails the gate. The negative suite must observe the
wrong stock expectation, a successful run followed by the exact payload
refusal, and a successful run followed by a matching compile diagnostic.
The payload refusal must name the control's staged path and its first
unproven token, `substr`. Only the driver's temporary directory may vary.
That last case must remain a **VM failure** because no bundle executed.

Each invocation replaces its reports in `target/compatibility/<minor>/`.
`gate.json` includes the environment, language suite totals, per-mode counts,
diagnostic counts, [detailed verdicts](../README.md#strict-results-and-detailed-verdicts)
and regression details. Its `checks` field records the
standard library, application and extension results. Exit 0 means the policy passed,
1 means a regression and 2 means setup, build, harness tests or report
validation failed. CI exports [path-free summaries](public.py) for upload even after a failure.
Local files retain raw diagnostics. The Actions job log remains available
for troubleshooting. Public summaries omit the inputs required by the raw
report comparator.

## macOS standalone smoke check

The [standalone smoke artifact](https://nwidart.github.io/phpc/guides/extensions/) uses the extracting
standalone launcher and `/usr/bin/sandbox-exec`, which exist only on macOS.
For each PHP minor, the `smoke-macos` job installs Homebrew PHP on `macos-15`,
builds the smoke artifact with a release-mode compiler and uploads the tool and
manifest for one day. The `fresh-mac` job downloads only the matching minor's
artifact on a new macOS runner of the same architecture. It checks out the
same revision for the checker and installs no PHP or Rust.

To exercise the transfer locally after running the gate, use a fresh
directory and simulate artifact transport dropping executable permissions.

~~~sh
work=$(mktemp -d)
python3 -B compatibility/extensions/smoke.py build "$work/build"
cp -R "$work/build" "$work/download"
chmod 600 "$work/download/tool"
python3 -B compatibility/extensions/smoke.py check "$work/download"
~~~

The checker uses a renamed copy with an empty PATH and sandbox restrictions,
then checks cold and warm launches and recovery from shared module damage.
A local check uses the same Mac. It cannot establish behavior on another host.

## Compare individual reports

Save a reviewed suite report outside the output directory before rerunning
the gate. Compare like modes, for example with PHP 8.4 local reports.

~~~sh
python3 compatibility/ci/compare.py baseline.json target/compatibility/8.4/local.json > changes.json
~~~

The comparator reads two driver reports, never a gate summary. It validates
the denominator, unique paths, hashes, stock and mode outcomes, and counts.
Older reports without detailed verdicts remain readable. For new reports
the comparator checks every verdict against its supporting fields and
recomputes the totals. A strict pass lost to an alternate output still
counts as a regression even when the PHPT matcher accepts that output.
It writes JSON to stdout and returns one of the following exit codes.

- **0** means no regression. Existing failures may remain. New passes are allowed.
- **1** identifies dropped cases, new failures, skips or unsupported results,
  lost run, VM or embedded passes, changed stock exits, or lost matching diagnostics
  without successful VM execution. It also flags a lost candidate expectation
  match without a strict pass, or a changed XFAIL verdict. Driver-reported signals and timeouts in
  the candidate fail even for previously failing cases. A nonzero exit alone
  cannot establish a signal. Classification relies on the driver's reason
  text and the visible portion of any child diagnostic.
- **2** rejects invalid or incomparable reports. The [runtime fingerprints](../README.md#runtime-identity-and-sharing-results),
  baseline choice, full PHP version, mode flags, automatic extension selection, include compilation strategy,
  worker count, deadline, memory
  policy, resource environment, optional module digests and per-test selections,
  and common case hashes
  (including external sources and staged dependencies) must match. Automatic
  registries must agree when both applications linked. A lost link remains a
  regression. Fingerprinted PHP installations can move without invalidating
  comparisons. Compare legacy reports only with other legacy reports using
  the same PHP path. Compiler paths, revisions and hashes can differ.
  The `changed` list names differences such as `sdk.runtime.libraries.pcre`.

### Optional trusted upstream evidence

Use the [explicit upstream instructions](../README.md#selected-upstream-tests)
only with reviewed compiler and test revisions in a separate disposable,
resource-limited environment without credentials or network access. Never
run a pull request checkout or its binaries there. Do not mount trusted
private suites in pull request jobs. The offline entry point stays local.
The separate Linux census uses its own fresh checkout of public PHP sources.

The same comparator accepts two saved raw `phpt.py --json` reports from
these runs, including reports with known failures. Retain the upstream checkout revision
separately. Use the same host and runtime for both. Keep these
reports private since diagnostic samples can contain paths or program data.
