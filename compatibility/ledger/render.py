"""Render only the sanitized ledger. No scripts, network resources or external links."""
from html import escape


def table(headings, rows):
    def cell(value):
        return f"{value:,}" if isinstance(value, int) else escape(value)

    header = "".join(f"<th>{escape(title)}</th>" for title in headings)
    body = []
    for row in rows:
        cells = "".join(f"<td>{cell(value)}</td>" for value in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<div><table><thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def ratio(value):
    return f"{value['matches']:,}/{value['total']:,}" if value["total"] else "—"


def summary(label, groups):
    def values(name, view):
        counts = view["counts"]
        return (name, ratio(view["verified_coverage"]), view["tested_agreement"]["total"],
                ratio(view["tested_agreement"]), counts["comparison_failure"],
                counts["expectation_only"], counts["xfail"], counts["diagnostic_only"],
                counts["matching_rejection"], counts["skip"],
                counts["unsupported"], counts["harness_error"], counts["unmeasured"])

    return table((label, "Verified", "Executed", "Agreement", "Differences", "Expectation only",
                  "Upstream XFAIL", "Unseeded diagnostic", "Compile match", "Skipped", "Unsupported",
                  "Runner error", "Unknown"),
                 (values(name, view) for name, view in groups.items()))


def render(report):
    identity = report["identity"]
    title = escape(f"PHP {identity['version']} · {identity['profile']} · {identity['sdk']}")
    parts = [f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{title}</title>
<style>
body {{margin:2rem auto;padding:0 1rem;max-width:95rem;font:1rem/1.5 system-ui;color:#17283a}}
div {{overflow:auto}} table {{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td {{padding:.4rem .65rem;text-align:right;white-space:nowrap;border-bottom:1px solid #ccd8df}}
th:first-child,td:first-child {{text-align:left;position:sticky;left:0;background:white}}
thead th,thead th:first-child {{background:#e5f1f2}}
summary {{cursor:pointer;font-weight:600;color:#075e61;padding:.35rem 0}}
pre {{overflow:auto}} h1 {{font-size:1.55rem}}
</style>
<body><h1>{title}</h1>
<p>Verified shows strict matches across all pinned paths. Agreement includes only completed
comparisons. The strict row requires all modes on the same path. Read each row independently.</p>"""]
    parts.append(summary("View", report["totals"]))
    parts.append("<details><summary>Snapshot identity</summary>")
    fields = [*identity.items(), ("manifest_sha256", report["manifest_sha256"]),
              ("provenance", report["provenance"]), ("selections", ", ".join(report["selections"]))]
    parts.append(table(("Field", "Value"), fields))
    parts.append("</details>")
    if report["conflicts"]:
        parts.append("<h2>Ownership conflicts</h2>")
        conflicts = ((p, ", ".join(names)) for p, names in report["conflicts"].items())
        parts.append(table(("Path", "Claimants"), conflicts))
    for key in ("owners", "suites"):
        parts.append(f"<h2>{key.title()}</h2>")
        for view in report["totals"]:
            parts.append(f"<details><summary>{escape(view)}</summary>")
            parts.append(summary(key.title(), {k: v[view] for k, v in report[key].items()}))
            parts.append("</details>")

    parts.append("<h2>Reported cases without strict agreement</h2>")
    views = list(report["totals"])
    parts.append(table(["Measured path", *views],
                       ([path, *(row[v] for v in views)] for path, row in sorted(report["evidence"].items())
                        if row["strict"] != "pass")))
    queue = report["queue"]
    unclaimed = sum(len(shard["unclaimed"]) for shard in queue.values())
    parts.append(f"<h2>Shard queue</h2><p>{unclaimed:,} unclaimed paths across {len(queue)} shards. "
                 "Review every case before running it. Claims only assign work.</p>")
    for name, shard in queue.items():
        paths = shard["unclaimed"]
        parts.append(f"<details><summary>{escape(name)} · {len(paths)}/{shard['total']} unclaimed"
                     f" · {len(shard['conflicts'])} conflicts</summary>")
        for label, entries in (("Unclaimed", paths), ("Conflicts", shard["conflicts"]),
                               ("Assigned", [f"{o}  {p}" for p, o in shard["assigned"].items()])):
            if entries:
                parts.append(f"<strong>{label}</strong><pre>" + escape("\n".join(entries)) + "</pre>")
        parts.append("</details>")
    return "\n".join([*parts, "</body></html>"])
