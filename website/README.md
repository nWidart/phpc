# phpc documentation

Start with [your first compile](src/content/docs/tutorials/first-compile.md). The [Starlight](https://starlight.astro.build/) site adds search, benchmark graphs and links to the detailed engineering notes in this repository.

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

Choose one [Diátaxis](https://diataxis.fr/) section in [src/content/docs](src/content/docs). Tutorials teach through a working example. How-to guides solve a task. Reference pages list facts. Explanations describe why something happens.

Register new pages in [the sidebar](astro.config.mjs). Use relative links with trailing slashes for the deployed site. Keep benchmark numbers tied to the linked reports and label each chart with units and direction.

## Publish manually

Pages is optional. Before enabling it, review site visibility and access to linked repository files. A public site can expose content from a private repository. Readers need repository access to open private links.

When ready, select GitHub Actions under Settings → Pages. Run the [Documentation workflow](../.github/workflows/docs.yml) manually from main. The configured URL is <https://nwidart.github.io/phpc/>. Pull requests only build the site.

## Add a benchmark

Write the full report under [benchmarks](../benchmarks) using the existing Result, Setup and Status headings. Add one entry to [records.json](src/benchmarks/records.json). The build uses this entry for the timeline, workload page, chart and full report. It checks for missing and duplicate records.

- Set `source` to the report path under benchmarks without the .md suffix. Keep the report title on line one.
- Record the first publication commit and its ISO timestamp. Add `measured` as YYYY-MM-DD when the run date is known. Keep tested revisions in the report.
- Choose one group and outcome from [the catalog](src/benchmarks/catalog.ts). Describe the workload and units in `metric`, supply numeric rows from the same experiment and summarize tradeoffs in `note`.
- For repeated runs, check fixture, environment and timing boundaries before extending [the history chart](src/benchmarks/History.astro). Keep separately timed pairs distinct.
