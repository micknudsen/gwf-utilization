from __future__ import annotations

import csv
import io
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from click.testing import CliRunner
from gwf.core import Context
from gwf.exceptions import GWFError
from gwf.utils import find_workflow

from gwf_utilization.main import (
    load_tracked_jobs,
    pretty_size,
    pretty_time,
    utilization,
)


def test_utilization_filters_tracked_jobs_by_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workflow_file = tmp_path / "workflow.py"
    workflow_file.write_text(
        "from gwf import Workflow\n"
        "gwf = Workflow()\n"
        "gwf.target('Align', inputs=[], outputs=['a.txt']) << 'touch a.txt'\n"
        "gwf.target('Report', inputs=[], outputs=['b.txt']) << 'touch b.txt'\n",
        encoding="utf-8",
    )
    state_directory = tmp_path / ".gwf"
    state_directory.mkdir()
    (state_directory / "slurm-backend-tracked.json").write_text(
        json.dumps({"Align": "12345", "Report": "67890"}), encoding="utf-8"
    )
    path, workflow_object = find_workflow(str(workflow_file))
    context = Context(str(tmp_path), {}, "slurm", path, workflow_object)
    get_jobs = Mock(return_value=[])
    monkeypatch.setattr("gwf_utilization.main.get_jobs", get_jobs)
    result = CliRunner().invoke(
        utilization, ["Ali*"], obj=context, catch_exceptions=False
    )

    assert result.exit_code == 0
    assert "Walltime Used" in result.output
    get_jobs.assert_called_once_with(["12345"])


@pytest.fixture
def accounted_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Context:
    workflow_file = tmp_path / "workflow.py"
    workflow_file.write_text(
        "from gwf import Workflow\n"
        "gwf = Workflow()\n"
        "for name in ['Retry', 'Done', 'Failed', 'Active', 'Queued', 'New']:\n"
        "    gwf.target(name, inputs=[], outputs=[f'{name}.txt']) << 'true'\n",
        encoding="utf-8",
    )
    (tmp_path / "Done.txt").touch()
    state_directory = tmp_path / ".gwf"
    state_directory.mkdir()
    (state_directory / "slurm-backend-tracked.json").write_text(
        json.dumps(
            {"Done": "1", "Retry": "2", "Failed": "3", "Active": "4", "Queued": "5"}
        ),
        encoding="utf-8",
    )
    path, workflow_object = find_workflow(str(workflow_file))
    context = Context(str(tmp_path), {}, "slurm", path, workflow_object)
    header = "JobName|JobID|State|NCPUS|Elapsed|TotalCPU|Timelimit|ReqMem|MaxRSS|NNodes"
    records = {
        "1": (
            "Done|1|COMPLETED|1|00:08:00|00:06:41|01:40:00|1Gn||1\n"
            "batch|1.batch|COMPLETED|1|00:08:00|00:06:41||1Gn|512M|1\n"
        ),
        "2": (
            "Retry|2|COMPLETED|1|00:10:00|00:06:40|01:40:00|1Gn||1\n"
            "batch|2.batch|COMPLETED|1|00:10:00|00:06:40||1Gn|512M|1\n"
        ),
        "3": (
            "Failed|3|TIMEOUT|1|01:40:00|00:06:40|01:40:00|1Gn||1\n"
            "batch|3.batch|CANCELLED by 1000|1|01:40:00|00:06:40||1Gn|768M|1\n"
        ),
        "4": "Active|4|RUNNING|1|00:00:30|00:00:00|00:01:00|1Gn||1\n",
        "5": "Queued|5|PENDING|1|00:00:00|00:00:00|Partition_Limit|1Gn||0\n",
    }

    def sacct(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, f"{header}\n{records[args[-1]]}")

    monkeypatch.setattr("gwf_utilization.accounting.subprocess.run", sacct)
    return context


@pytest.mark.parametrize("include_all", [False, True])
def test_utilization_shows_status_and_available_usage(
    accounted_workflow: Context, include_all: bool
) -> None:
    result = CliRunner().invoke(
        utilization,
        ["--all"] if include_all else [],
        obj=accounted_workflow,
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    rows = {}
    for line in result.output.splitlines():
        if line.startswith("|"):
            target, *cells = (cell.strip() for cell in line.split("|")[1:-1])
            rows[target] = cells

    assert rows.pop("Target")[0] == "Status"
    assert rows["Done"][0] == "COMPLETED"
    assert rows["Retry"][5] == "512.0 MB"
    if include_all:
        assert rows["Retry"][0] == "SHOULDRUN"
        assert rows["Failed"][0] == "FAILED (TIMEOUT)"
        assert rows["Failed"][5] == "768.0 MB"
        assert rows["Active"][0] == "RUNNING"
        assert rows["Active"][3] == "00:00:30"
        assert rows["Active"][5] == rows["Active"][7] == "-"
        assert rows["Queued"] == ["SUBMITTED"] + ["-"] * 10
        assert rows["New"] == ["SHOULDRUN"] + ["-"] * 10
    else:
        assert set(rows) == {"Done", "Retry"}
        assert rows["Retry"][0] == "COMPLETED"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ([], ["Retry", "Done"]),
        (["--sort-by", "average"], ["Done", "Retry"]),
        (["--sort-direction", "ascending"], ["Done", "Retry"]),
        (["--sort-direction", "descending"], ["Retry", "Done"]),
        # Both CPU percentages round to 6.7 in the report.
        (["--sort-by", "cpu"], ["Retry", "Done"]),
        (["--all"], ["Retry", "Done", "Failed", "Active", "Queued", "New"]),
        (
            ["--all", "--sort-by", "average"],
            ["Done", "Retry", "Active", "Failed", "Queued", "New"],
        ),
        (
            ["--all", "--sort-by", "cpu,memory,walltime"],
            ["Retry", "Failed", "Done", "Active", "Queued", "New"],
        ),
        (
            ["--all", "--sort-by", "memory,walltime", "--sort-direction", "descending"],
            ["Failed", "Retry", "Done", "Active", "Queued", "New"],
        ),
    ],
)
def test_utilization_sort_order(accounted_workflow, options, expected) -> None:
    result = CliRunner().invoke(
        utilization, options, obj=accounted_workflow, catch_exceptions=False
    )
    assert result.exit_code == 0
    names = [
        line.split("|")[1].strip()
        for line in result.output.splitlines()
        if line.startswith("|")
    ]
    assert names == ["Target", *expected]


@pytest.mark.parametrize("flag", ["--json", "--parseable"])
def test_machine_readable_report(accounted_workflow, flag) -> None:
    result = CliRunner().invoke(
        utilization,
        [flag, "--all", "--sort-by", "average", "Retry", "Done", "Queued"],
        obj=accounted_workflow,
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    expected = {
        "target": "Done",
        "status": "COMPLETED",
        "cores": 1,
        "allocated_walltime_seconds": 6000,
        "used_walltime_seconds": 480,
        "allocated_memory_bytes": 2**30,
        "used_memory_bytes": 2**29,
        "allocated_cpu_seconds": 6000,
        "used_cpu_seconds": 401,
        "walltime_percent": 8.0,
        "memory_percent": 50.0,
        "cpu_percent": 401 / 6000 * 100,
    }
    if flag == "--json":
        rows = json.loads(result.output)
        assert rows[0] == expected
        missing = None
    else:
        rows = list(csv.DictReader(io.StringIO(result.output), dialect="excel-tab"))
        assert rows[0] == {key: str(value) for key, value in expected.items()}
        missing = ""
    assert [row["target"] for row in rows] == ["Done", "Retry", "Queued"]
    assert rows[-1]["status"] == "SUBMITTED"
    assert all(
        rows[-1][field] == missing for field in expected.keys() - {"target", "status"}
    )


@pytest.mark.parametrize("flag", ["--json", "--parseable"])
def test_machine_readable_empty_report(accounted_workflow, flag) -> None:
    result = CliRunner().invoke(utilization, [flag, "New"], obj=accounted_workflow)
    assert result.exit_code == 0
    if flag == "--json":
        assert json.loads(result.output) == []
    else:
        (header,) = csv.reader(io.StringIO(result.output), dialect="excel-tab")
        assert header[:2] == ["target", "status"]
        assert len(header) == 12


def test_machine_readable_flags_conflict(accounted_workflow) -> None:
    result = CliRunner().invoke(
        utilization, ["--json", "--parseable"], obj=accounted_workflow
    )
    assert result.exit_code == 2
    assert "Choose only one of --json and --parseable" in result.output


@pytest.mark.parametrize(
    ("option", "value"),
    [("--sort-by", "cpu,disk"), ("--sort-by", "cpu,"), ("--sort-direction", "down")],
)
def test_utilization_rejects_invalid_sort_options(option, value) -> None:
    result = CliRunner().invoke(utilization, [option, value], obj=object())
    assert result.exit_code == 2
    assert f"Invalid value for '{option}'" in result.output


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "00:00:00"), (65, "00:01:05"), (90061, "1-01:01:01")],
)
def test_pretty_time(seconds: int, expected: str) -> None:
    assert pretty_time(seconds) == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [(0, "0 B"), (1024, "1.0 KB"), (3 * 1024**2, "3.0 MB")],
)
def test_pretty_size(size: int, expected: str) -> None:
    assert pretty_size(size) == expected


def test_load_tracked_jobs_returns_empty_mapping_when_state_file_is_missing(
    tmp_path: Path,
) -> None:
    assert load_tracked_jobs(tmp_path) == {}


def test_load_tracked_jobs_reads_valid_state_file(tmp_path: Path) -> None:
    state_directory = tmp_path / ".gwf"
    state_directory.mkdir()
    (state_directory / "slurm-backend-tracked.json").write_text(
        json.dumps({"align": "12345"}), encoding="utf-8"
    )

    assert load_tracked_jobs(tmp_path) == {"align": "12345"}


def test_load_tracked_jobs_rejects_invalid_state_file(tmp_path: Path) -> None:
    state_directory = tmp_path / ".gwf"
    state_directory.mkdir()
    (state_directory / "slurm-backend-tracked.json").write_text(
        json.dumps(["12345"]), encoding="utf-8"
    )

    with pytest.raises(GWFError, match="Invalid tracked-job state file"):
        load_tracked_jobs(tmp_path)
