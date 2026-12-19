# Working on phpc

phpc compiles selected PHP code with Rust and leaves the rest to Zend.
Preserve stock PHP return values, output, and errors. If a runtime guard fails,
fall back to the original PHP. Test both paths for every new compiler pattern.

## Start in a worktree

- For each independent change, use one linked Git worktree, one topic branch,
  and one pull request. Read-only reviews and questions need none of these.
- Before editing, run `git worktree list` and `git status -sb`. Reuse the
  worktree assigned to this task. Keep the primary checkout on `main` clean.
- If you need a new worktree, fetch `origin` and run
  `git worktree add -b feat/short-name ../phpc-short-name origin/main`
  with a descriptive branch and unused path. Work inside that directory.
  For dependent work, use the prerequisite branch as both starting point and PR base.
- Preserve other people's changes. Never push directly to `main`.

## Verify the change

- See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and contribution rules.
  Update the docs alongside behavior changes.
- For code changes run `cargo fmt --check` and `cargo test --locked`.
  Embedded tests can skip without [PHPC_EMBED_RUNTIME](website/src/content/docs/guides/executable.md).
- For PHP behavior changes also run `python3 compatibility/phpt.py`.
  See the [compatibility guide](compatibility/README.md) for prerequisites.
- For performance claims, document the setup, gains, and losses in
  [benchmarks](benchmarks/README.md). Treat small shared-runner differences as noise.
- For docs-only changes, verify links and examples. Always run
  `git diff --cached --check` and review the staged diff before committing.

## Write benchmark reports

- Put each new measured experiment in its own Markdown file under
  [benchmarks](benchmarks/README.md) and link it from the index. Preserve earlier
  results. Mark superseded reports historical and link to their replacements.
- Start with a short `# Title`, then `**Result:**`, `**Setup:**` and `**Status:**`
  (Current or Historical). Lead with what changed, the workload, baseline and
  candidate values with units, and the practical takeaway. Include regressions,
  mixed results and inconclusive runs. Keep detailed tables below the summary.
- Record the run date, tested revisions, hardware and host load, OS, PHP and
  framework versions, flags, fixture, warmup, sample count and timing boundaries.
  Give reproduction commands and explain how you checked output and failures.
  For latency include p50, p95 and worst stalls when available. Separate cold
  starts from warm runs and isolated probes from whole applications.
- Follow [Add a benchmark](website/README.md#add-a-benchmark) in the same PR.
  Commit the report first so its publication SHA and timestamp are available
  for [records.json](website/src/benchmarks/records.json). Keep these distinct
  from the tested revisions and measurement date. Never invent missing data.
  Update the matching entry when correcting an existing report.
- Choose the workload and outcome from [the catalog](website/src/benchmarks/catalog.ts).
  Give the chart a metric, units and direction. Check every label and value
  against the report. Compare like-for-like runs only. Connect points in a
  history chart only when the fixture, environment and timing boundaries match.
  Show separate runs as separate pairs.
- Run `npm ci` and `npm run build` in `website/`. Check the timeline order,
  workload and outcome filters, chart values and links to the full report
  and publication commit.

## Open the PR

- Commit only task files. Follow [Conventional Commits](CONTRIBUTING.md#commits)
  with a short imperative description, e.g. `fix(cli): report missing PHP binaries`.
  Run `python3 .github/check_commits.py origin/main HEAD` and review the full
  branch diff before pushing. Substitute the actual PR base for stacked changes.
- For local-only tasks, stop before pushing. Otherwise push the topic branch
  and open a PR against `main` by default. Update the
  existing PR for follow-up work. Explain why the change is needed, what
  changed, which checks ran, and what was skipped or remains unverified.
- Share the PR link and start monitoring immediately.

## Babysit the PR

- Check existing review threads, then watch for new feedback, conflicts, and
  check results. Use the host's PR watcher when available. Track CI, PHP
  compatibility, and [Benchmarks](benchmarks/ci/README.md) on the latest push.
- Read failing logs and benchmark summaries. Fix regressions and address
  actionable feedback in the same worktree. Explain disagreements with evidence.
  Rerun a failed job only when the evidence points to a transient failure.
- After each fix, rerun affected checks, push to the same branch, and verify
  the new revision. Never bypass checks or dismiss reviews to get a green PR.
- Hand back when checks pass, conflicts are clear, and actionable feedback is
  addressed. Report the PR link, check results, and any outstanding approvals.
  If blocked or unable to monitor, say what remains and why. Stop if the PR
  closes or the user asks. Merge only with explicit authorization.
