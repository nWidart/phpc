---
title: Methodology
---

## Read a comparison

Compare rows within a chart. Lower times and smaller files are better. Higher throughput and a higher share of responses delivered on time are better. Each bar starts at zero.

The original reports used a shared 16-core Apple M3 Max with PHP 8.4.29 NTS. Host load varied. Check each report for the PHP flags, sample count, warmups and failures. A median (p50) describes a typical run. The p95 shows how slow the tail gets. A high request rate can hide rejected requests or long stalls.

## Follow development

The [timeline](../timeline/) uses the first Git commit that added each report. Its publication date can differ from the measurement date. The linked publication commit may also differ from the builds tested. See **Setup** in the full report for available revisions.

Historical reports have a newer follow-up. Outcome labels summarize the highlighted experiment. A baseline establishes a comparison, and mixed results mean the change helped one case but hurt another. A diagnostic control may disable real behavior and cannot predict an application speedup.

Only connect builds tested together under matching conditions. The [JSON history](../json/) separates paired runs even when they use the same fixture.

## Reproduce a result

Open a report and use its runner and fixture from a trusted checkout. Match the build revision, host, PHP settings, cache state and process lifetime. Alternate the baseline and candidate on an idle host. Record both commits and the run date alongside the raw output.

See the [default runner instructions](https://github.com/nWidart/phpc/blob/main/benchmarks/methodology.md) and [PR comparison procedure](https://github.com/nWidart/phpc/tree/main/benchmarks/ci).
