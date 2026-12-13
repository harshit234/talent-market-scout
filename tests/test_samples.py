"""Validate the published research runs offline, including their retrieval history."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from scout.render import markdown
from scout.report import MarketBrief
from scout.state import Attempt

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@pytest.mark.parametrize("case", ["clear", "clarified"])
def test_published_run(case):
    path = SAMPLES / case
    report = MarketBrief.model_validate_json((path / "brief.json").read_bytes())
    assert markdown(report) == (path / "brief.md").read_text(encoding="utf-8")
    run = json.loads((path / "run.json").read_text(encoding="utf-8"))
    notes = report.run_notes
    assert report.mode == "live_adzuna" and run["request"] == notes.requested
    assert [pair.model_dump() for pair in notes.questions] == run["questions"]
    if case == "clear":
        assert not notes.questions and run["statuses"] == ["brief_ready"]
        assert not notes.partial and len(run["searches"]) == 1
    else:
        assert run["statuses"] == ["clarification_required", "partial_brief"]
        assert run["searches_before_reply"] == 0
        assert [pair.answer for pair in notes.questions] == [report.role, report.location]
        assert len(run["searches"]) == 2 and notes.retrieval_partial
    ids = set()
    for row, search in zip(run["searches"], notes.searches, strict=True):
        attempt = Attempt.model_validate(row)
        stats = attempt.stats
        query = attempt.query
        assert query.fingerprint(run["country"]) == attempt.query_fingerprint
        assert (search.title, search.location, search.days) == (
            query.title,
            query.location,
            query.days,
        )
        assert stats and stats.pages == 1
        assert (
            stats.raw
            == attempt.received
            == (stats.invalid + stats.excluded + stats.duplicates + attempt.added)
        )
        assert search.failed == bool(attempt.error)
        assert attempt.added == search.added == len(set(attempt.added_ids))
        assert ids.isdisjoint(attempt.added_ids)
        ids.update(attempt.added_ids)
    assert ids == {s.source_id for s in report.sources}
    assert sum(run["batch_sizes"]) == len(ids)
    assert all(1 <= size <= 40 for size in run["batch_sizes"])
    for source in report.sources:
        url = urlsplit(source.url)
        assert url.scheme == "https" and url.netloc == urlsplit(run["source_url"]).netloc
        assert not url.query and not url.fragment
        assert source.source_id == "adzuna:" + url.path.rstrip("/").split("/")[-1]
