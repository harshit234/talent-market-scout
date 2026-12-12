"""Run the CLI in separate processes so in-memory state cannot mask a restart bug."""

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


def cli(db, *args, text="", success=True):
    result = subprocess.run(
        [sys.executable, "-Werror", "-m", "scout", "--db", str(db), *args],
        text=True,
        input=text,
        capture_output=True,
        timeout=45,
    )
    if success:
        assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    return result


def test_terminal_pause_and_restart(tmp_path):
    db = tmp_path / "local folder" / "scout.sqlite"
    first = cli(db, "--request", "Engineer, Texas", "--review", text=":pause\n")
    assert "Pending prompt saved" in first.stdout
    thread = re.search(r"--resume ([0-9a-f]+)", first.stdout)[1]
    second = cli(db, "--resume", thread, text="Software Engineer\nAustin, Texas\n:pause\n")
    assert "review_required" in second.stdout
    assert "0 simulated" in second.stdout
    third = cli(db, "--resume", thread, text="edit\n35\n14\n")
    assert "ready_for_analysis" in third.stdout
    report = json.loads(cli(db, "--show", thread, "--json").stdout)
    assert report["mode"] == "offline_fixture"
    assert report["thread_id"] == thread and report["interrupt_id"] is None
    assert report["plan"]["target"] == 35 and len(report["searches"]) == 1
    assert report["searches"][0]["query"] == {
        "title": "Software Engineer",
        "location": "Austin, Texas",
        "days": 14,
    }


def test_two_cli_processes_cannot_consume_the_same_prompt(tmp_path):
    db = tmp_path / "race.sqlite"
    start = json.loads(
        cli(db, "--request", "Data Analyst, Bangalore", "--review", "--json").stdout
    )
    assert start["status"] == "review_required" and not start["searches"]

    def submit():
        return cli(
            db,
            "--resume",
            start["thread_id"],
            "--interrupt-id",
            start["interrupt_id"],
            "--reply",
            '{"action":"approve"}',
            "--json",
            success=False,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(submit) for _ in range(2)]
        accepted, rejected = sorted((f.result() for f in results), key=lambda r: r.returncode)
    assert accepted.returncode == 0 and len(json.loads(accepted.stdout)["searches"]) == 1
    assert rejected.returncode != 0 and "no pending" in rejected.stderr


def test_terminal_corrects_bad_input_before_cancel(tmp_path):
    result = cli(
        tmp_path / "retry.sqlite",
        "--request",
        "Data Analyst, Bangalore",
        "--review",
        text="edit\n12\n61\ncancel\n",
    )
    assert "Invalid reply" in result.stdout
    assert "cancelled" in result.stdout and "1 simulated" not in result.stdout
