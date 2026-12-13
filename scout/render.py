"""Two views of a verified brief. The renderer never invokes the model or recomputes claims."""

import html
import re
from pathlib import Path
from urllib.parse import quote

from .listings import safe_link
from .report import MarketBrief, Source


def escape(text: str) -> str:
    """Keep provider and user text inside the current Markdown line and table cell."""
    plain = html.escape(" ".join(text.split()), quote=False)
    return re.sub(r"([\\|\[\]*\x60_~])", r"\\\1", plain)


def reference(index: int, source: Source) -> str:
    label = f"S{index}"
    url = safe_link(source.url)
    if not url:
        return label
    encoded = quote(url, safe=":/%?&=+#,;@~-")
    return f"[{label}]({encoded})"


def markdown(brief: MarketBrief) -> str:
    notes, rec, outlook = brief.run_notes, brief.recommendations, brief.hiring_outlook
    origin = "Synthetic example"
    if brief.mode == "live_adzuna":
        origin = "[The Adzuna API](https://www.adzuna.co.uk/)"
    stamp = brief.as_of[:10] if brief.as_of else "Date unavailable"
    scope = "Partial sample" if notes.partial else "Sample"
    sources = {s.source_id: reference(i, s) for i, s in enumerate(brief.sources, 1)}
    lines = [
        f"# {escape(brief.role)} · {escape(brief.location)}",
        "",
        f"**{origin}** · {escape(stamp)} · {scope} of {notes.postings_analysed} ads",
        "",
        escape(brief.summary),
        "",
        f"**Hiring outlook — {outlook.label}** · {outlook.confidence} confidence",
        "",
        escape(outlook.reason),
        "",
        "## Recommendations",
        "",
        f"- Use **{escape(rec.job_title)}** as the job title.",
        "- " + escape(rec.salary_guidance),
    ]
    if rec.top_skills:
        names = ", ".join(escape(skill) for skill in rec.top_skills)
        lines.append(f"- Lead with **{names}** where they match the actual work.")
    else:
        lines.append(
            "- Confirm essential skills with the hiring manager before drafting the ad."
        )
    lines.extend(
        [
            "",
            "## Findings",
            "",
            "| Finding | Supporting ads | Confidence | Example sources |",
            "| --- | ---: | --- | --- |",
        ]
    )
    for insight in brief.insights:
        examples = ", ".join(sources[key] for key in insight.posting_ids[:3]) or "—"
        base = str(insight.denominator) if insight.denominator else "—"
        support = f"{insight.support} / {base}" if insight.denominator else "Unavailable"
        lines.append(
            f"| {escape(insight.finding)} | {support} | {insight.confidence} | {examples} |"
        )
    lines.extend(
        [
            "",
            "## Run notes",
            "",
            f"- Request — {escape(notes.requested)}",
            f"- Plan — {notes.review}. Target of {notes.target} unique ads. "
            f"Reviewed {notes.skill_rows_reviewed} ads for skills.",
        ]
    )
    for q in notes.questions:
        lines.append(f"- {escape(q.question)} **{escape(q.answer or 'No answer supplied')}**")
    for search in notes.searches:
        result = " (source error)" if search.failed else ""
        lines.append(
            f"- {escape(search.title)} in {escape(search.location)}, "
            f"{search.days} days — {search.added} new ads{result}."
        )
    for item in notes.assumptions + notes.warnings:
        lines.append(f"- {escape(item)}")
    if notes.summary_source == "fallback":
        lines.append(
            "- Used a verified template because the model selection was unavailable or invalid."
        )
    lines.extend(
        [
            "",
            "<details>",
            f"<summary>Source index · {len(sources)} ads</summary>",
            "",
            "| Source | Posting ID | Job title | Employer | Posted (UTC) |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for s in brief.sources:
        date = s.posted_at[:10] if s.posted_at else "—"
        lines.append(
            f"| {sources[s.source_id]} | {escape(s.source_id)} | "
            f"{escape(s.title or '—')} | {escape(s.employer or '—')} | {escape(date)} |"
        )
    lines.extend(
        ["", "The JSON brief lists every supporting ID for each finding.", "", "</details>", ""]
    )
    return "\n".join(lines)


def export(brief: MarketBrief, directory: Path) -> None:
    """Create a pair without overwriting previously reviewed files."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    outputs = {
        "brief.json": brief.model_dump_json(indent=2) + "\n",
        "brief.md": markdown(brief),
    }
    created = []
    try:
        for name, content in outputs.items():
            path = directory / name
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(path)
                stream.write(content)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
