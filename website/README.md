# phpc documentation

[Install phpc](src/content/docs/getting-started/install.md), then start with [your first web page](src/content/docs/tutorials/first-page.md) or [your first compile](src/content/docs/tutorials/first-compile.md). All phpc documentation lives in this [Starlight](https://starlight.astro.build/) site, with search and benchmark graphs. Benchmark reports stay under [benchmarks](../benchmarks/README.md), and each example, fixture and tool keeps a README next to its code.

## Run locally

Use Node.js 24 and npm. From the repository root, run

```sh
cd website
npm ci
npm run dev
```

Open [the local site](http://localhost:4321/phpc/). To check the static build and Pagefind search, stop the development server and run

```sh
npm run build
npm run preview
```

## Edit a page

Choose one [Diátaxis](https://diataxis.fr/) section in [src/content/docs](src/content/docs). Getting started holds the installation guide. Tutorials teach through a working example. How-to guides solve a task. Reference pages list facts. Explanations describe why something happens.

Register new pages in [the sidebar](astro.config.mjs). Detailed pages go in the collapsed In depth and Compiler internals groups. Use relative links with trailing slashes for the deployed site. Link to repository files with full GitHub URLs. From files outside the site, link to the published page. Keep benchmark numbers tied to the linked reports and label each chart with units and direction.

## Publish to GitHub Pages

The [Documentation workflow](../.github/workflows/docs.yml) builds pull requests that change the website, benchmark Markdown, the Composer launcher, its feed test or the workflow itself. Edits to this README alone skip the build.

Merging those changes into `main` automatically publishes [the site](https://nwidart.github.io/phpc/). To rebuild without a commit, run **Documentation** from `main` in GitHub Actions. Other branches can only preview the build.

## Composer repository

The static build serves [Composer package metadata](src/pages/composer/packages.json.ts) at `/phpc/composer/packages.json`. It reads the version from the committed [launcher](../packages/composer/bin/phpc) and pins it at the checkout commit, ignoring uncommitted launcher edits. Preserve the previous version’s Git reference and Composer checksum in the feed when adding a new release so older version constraints still resolve. The build uses the GitHub Actions repository name or the local GitHub origin. Source archives and checkouts without a GitHub origin produce an empty feed. Use the [path repository](src/content/docs/guides/packages.md#test-a-local-checkout) to test edits directly.

After building in a GitHub checkout, run `sh ../packages/test-feed.sh` from `website/` with Composer 2 installed. The test resolves the release offline and installs the launcher from a local mirror using the generated checksum.

## Add a benchmark

Write the full report under [benchmarks](../benchmarks) using the existing Result, Setup and Status headings. Add one entry to [records.json](src/benchmarks/records.json). The build uses this entry for the timeline, workload page, chart and full report. It checks for missing and duplicate records.

- Set `source` to the report path under benchmarks without the .md suffix. Keep the report title on line one.
- Record the first publication commit and its ISO timestamp. Add `measured` as YYYY-MM-DD when the run date is known. Keep tested revisions in the report.
- Choose one group and outcome from [the catalog](src/benchmarks/catalog.ts). Describe the workload and units in `metric`, supply numeric rows from the same experiment and summarize tradeoffs in `note`.
- For repeated runs, check fixture, environment and timing boundaries before extending [the history chart](src/benchmarks/History.astro). Keep separately timed pairs distinct.
