"""The ``gwf utilization`` command."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from dataclasses import dataclass
from inspect import signature
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import click
from gwf import Workflow
from gwf.backends.base import BackendStatus
from gwf.backends.slurm import SLURM_JOB_STATES, SLURM_LONG_STATES
from gwf.core import (
    CachedFilesystem,
    Context,
    Graph,
    Status,
    Target,
    get_spec_hashes,
    pass_context,
)
from gwf.exceptions import GWFError
from gwf.filtering import filter_names
from gwf.scheduling import get_status_map
from texttable import Texttable

from gwf_utilization.accounting import Job, get_jobs

HEADERS = (
    "Target",
    "Status",
    "Cores",
    "Walltime Alloc",
    "Walltime Used",
    "Memory Alloc",
    "Memory Used",
    "CPU Time Alloc",
    "CPU Time Used",
    "Walltime %",
    "Memory %",
    "CPU %",
)
SORT_FIELDS = ("average", "cpu", "memory", "walltime")


@dataclass(frozen=True)
class _ReportRow:
    target: str
    status: str
    job: Job | None

    def sort_key(self, fields: tuple[str, ...], descending: bool) -> tuple[float, ...]:
        if self.job is None:
            return (math.inf,) * len(fields)

        values = {
            "cpu": self.job.cpu_utilization,
            "memory": self.job.memory_utilization,
            "walltime": self.job.walltime_utilization,
        }
        if "average" in fields:
            available = [value for value in values.values() if value is not None]
            values["average"] = sum(available) / len(available) if available else None

        # A missing measurement sorts last in either direction.
        direction = -1 if descending else 1
        return tuple(
            math.inf if values[field] is None else direction * values[field]
            for field in fields
        )


def pretty_time(time_in_seconds: int | None) -> str:
    """Format a duration in Slurm's human-readable time format."""
    if time_in_seconds is None:
        return "-"
    minutes, seconds = divmod(time_in_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    result = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{days}-{result}" if days else result


def pretty_size(size_in_bytes: int | None) -> str:
    """Format a byte count using binary (1024-based) units."""
    if size_in_bytes is None:
        return "-"
    if size_in_bytes == 0:
        return "0 B"

    units = ("B", "KB", "MB", "GB", "TB", "PB")
    exponent = min(int(math.log(size_in_bytes, 1024)), len(units) - 1)
    value = round(size_in_bytes / 1024**exponent, 2)
    return f"{value} {units[exponent]}"


def load_tracked_jobs(working_dir: str | Path) -> dict[str, str]:
    """Load the Slurm job IDs that gwf tracks in a working directory."""
    path = Path(working_dir) / ".gwf" / "slurm-backend-tracked.json"
    try:
        with path.open(encoding="utf-8") as state_file:
            data: Any = json.load(state_file)
    except FileNotFoundError:
        return {}

    if not isinstance(data, dict) or not all(
        isinstance(name, str) and isinstance(job_id, str)
        for name, job_id in data.items()
    ):
        raise GWFError(f"Invalid tracked-job state file: {path}")
    return data


def _format_percentage(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def _metrics(job: Job | None) -> tuple[str, ...]:
    if job is None:
        return ("-",) * (len(HEADERS) - 2)

    cores = job.allocated_cores
    return (
        "-" if cores is None else str(cores),
        pretty_time(job.allocated_time_per_core),
        pretty_time(job.used_walltime),
        pretty_size(job.allocated_memory),
        pretty_size(job.used_memory),
        pretty_time(job.allocated_cpu_time),
        pretty_time(job.used_cpu_time),
        _format_percentage(job.walltime_utilization),
        _format_percentage(job.memory_utilization),
        _format_percentage(job.cpu_utilization),
    )


def _backend_status(job: Job | None) -> BackendStatus:
    if job is None:
        return BackendStatus.UNKNOWN
    if job.state in ("COMPLETING", "STOPPED"):
        return BackendStatus.RUNNING
    if job.state == "CONFIGURING":
        return BackendStatus.SUBMITTED
    short_state = SLURM_LONG_STATES.get(job.state, job.state)
    return SLURM_JOB_STATES.get(short_state, BackendStatus.UNKNOWN)


def _all_rows(
    ctx: Context,
    graph: Graph,
    fs: CachedFilesystem,
    matches: list[Target],
    tracked_jobs: dict[str, str],
) -> Iterator[_ReportRow]:
    if not matches:
        return

    kwargs = {}
    endpoints = matches
    if "require_all_outputs" in signature(get_status_map).parameters:
        require_all_outputs = ctx.config.get("require_all_outputs", True)
        kwargs["require_all_outputs"] = require_all_outputs
        if not require_all_outputs:
            # Use the workflow endpoints to keep gwf's required outputs.
            endpoints = list(graph.endpoints())

    # Dependencies can affect a selected target's gwf status.
    needed = set(endpoints)
    remaining = endpoints.copy()
    while remaining:
        dependencies = graph.dependencies[remaining.pop()] - needed
        needed.update(dependencies)
        remaining.extend(dependencies)

    job_ids = [
        tracked_jobs[target.name]
        for target in graph.targets.values()
        if target in needed and target.name in tracked_jobs
    ]
    jobs = {job.job_id: job for job in get_jobs(job_ids, include_incomplete=True)}
    jobs_by_target = {
        target: jobs.get(tracked_jobs.get(target.name)) for target in needed
    }

    backend = SimpleNamespace(
        status=lambda target: _backend_status(jobs_by_target[target])
    )
    spec_hashes = get_spec_hashes(working_dir=ctx.working_dir, config=ctx.config)
    statuses = get_status_map(
        graph, fs, spec_hashes, backend, endpoints=endpoints, **kwargs
    )

    for target in matches:
        job = jobs_by_target[target]
        status = statuses[target]
        label = status.name
        if status == Status.FAILED and job is not None and job.state != label:
            label = f"{label} ({job.state})"
        yield _ReportRow(
            target.name, label, None if status == Status.SUBMITTED else job
        )


def _parse_sort_fields(
    ctx: click.Context, param: click.Parameter, value: str | None
) -> tuple[str, ...]:
    if value is None:
        return ()
    choice = click.Choice(SORT_FIELDS)
    return tuple(
        choice.convert(field.strip(), param, ctx) for field in value.split(",")
    )


@click.command()
@click.option(
    "--all", "include_incomplete", is_flag=True, help="Include incomplete targets."
)
@click.option(
    "--sort-by",
    callback=_parse_sort_fields,
    help=f"Sort by comma-separated fields in priority order: {', '.join(SORT_FIELDS)}.",
)
@click.option(
    "--sort-direction",
    type=click.Choice(["ascending", "descending"]),
    help="Sort ascending (default) or descending. Used alone, sorts by average.",
)
@click.argument("targets", nargs=-1)
@pass_context
def utilization(
    ctx: Any,
    targets: tuple[str, ...],
    include_incomplete: bool,
    sort_by: tuple[str, ...],
    sort_direction: str | None,
) -> None:
    """Report allocated and used Slurm resources for workflow TARGETS."""
    if ctx.backend != "slurm":
        raise GWFError("Utilization plugin only works for Slurm backend!")

    workflow = Workflow.from_context(ctx)
    fs = CachedFilesystem()
    # gwf 2 requires a filesystem argument. gwf 3 removed it.
    if "fs" in signature(Graph.from_targets).parameters:
        graph = Graph.from_targets(workflow.targets, fs=fs)
    else:
        graph = Graph.from_targets(workflow.targets)
    matches = list(graph.targets.values())
    if targets:
        matches = list(filter_names(matches, targets))

    tracked_jobs = load_tracked_jobs(ctx.working_dir)
    if include_incomplete:
        rows = list(_all_rows(ctx, graph, fs, matches, tracked_jobs))
    else:
        job_ids = [
            tracked_jobs[target.name]
            for target in matches
            if target.name in tracked_jobs
        ]
        rows = [_ReportRow(job.name, job.state, job) for job in get_jobs(job_ids)]

    if sort_by or sort_direction:
        fields = sort_by or ("average",)
        descending = sort_direction == "descending"
        rows.sort(key=lambda row: row.sort_key(fields, descending))
    table = Texttable()
    table.set_deco(Texttable.BORDER | Texttable.HEADER | Texttable.VLINES)
    table.set_max_width(0)
    table.set_header_align("l" * len(HEADERS))
    table.set_cols_align(["l", "l", *("r" for _ in HEADERS[2:])])
    table.set_cols_dtype(["t"] * len(HEADERS))
    table.header(HEADERS)
    for row in rows:
        table.add_row((row.target, row.status, *_metrics(row.job)))
    click.echo(table.draw())
