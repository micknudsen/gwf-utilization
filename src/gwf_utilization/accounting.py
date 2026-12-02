"""Read resource-accounting information from Slurm's :command:`sacct`."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 60 * SECONDS_PER_MINUTE
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR

MEMORY_EXPONENTS = {"": 0, "K": 10, "M": 20, "G": 30, "T": 40, "P": 50}
MEMORY_PATTERN = re.compile(r"(?P<amount>\d+)(?P<unit>[KMGTP]?)(?P<scope>[cn]?)$")
JOB_ID_PATTERN = re.compile(r"\d+(?:\.batch)?$")

SLURM_SACCT_COLS = (
    "JobName",
    "JobID",
    "State",
    "NCPUS",
    "Elapsed",
    "TotalCPU",
    "Timelimit",
    "ReqMem",
    "MaxRSS",
    "NNodes",
)


@dataclass(frozen=True, slots=True)
class Job:
    """Resource allocation and observed usage for one Slurm job."""

    name: str
    cores: int | None
    nodes: int | None
    allocated_time_per_core: int | None
    used_walltime: int | None
    used_cpu_time: int | None
    allocated_memory: int | None
    used_memory: int | None
    job_id: str = ""
    state: str = "COMPLETED"

    @property
    def allocated_cores(self) -> int | None:
        """Return the number of CPU cores allocated across all nodes."""
        if self.cores is None or self.nodes is None:
            return None
        return self.cores * self.nodes

    @property
    def allocated_cpu_time(self) -> int | None:
        """Return the total CPU time allocated for the job, in seconds."""
        if self.allocated_time_per_core is None or self.cores is None:
            return None
        return self.allocated_time_per_core * self.cores

    @property
    def walltime_utilization(self) -> float | None:
        """Return used walltime as a percentage of allocated walltime."""
        return _percentage(self.used_walltime, self.allocated_time_per_core)

    @property
    def cpu_utilization(self) -> float | None:
        """Return used CPU time as a percentage of allocated CPU time."""
        return _percentage(self.used_cpu_time, self.allocated_cpu_time)

    @property
    def memory_utilization(self) -> float | None:
        """Return peak memory as a percentage of allocated memory."""
        return _percentage(self.used_memory, self.allocated_memory)


def _percentage(used: int | None, allocated: int | None) -> float | None:
    """Calculate a utilization percentage when both measurements are available."""
    if used is None or allocated is None:
        return None
    return used / allocated * 100 if allocated else 0.0


def _seconds(time_string: str) -> int:
    """Convert Slurm's ``[[days-]hours:]minutes:]seconds`` format to seconds."""
    value = time_string.split(".", maxsplit=1)[0]
    days, separator, clock = value.partition("-")
    if not separator:
        clock = days
        days = "0"

    try:
        fields = [int(field) for field in clock.split(":")]
    except ValueError as error:
        raise ValueError(f"Invalid Slurm duration: {time_string!r}") from error

    if not 1 <= len(fields) <= 3 or any(field < 0 for field in fields):
        raise ValueError(f"Invalid Slurm duration: {time_string!r}")

    seconds, minutes, hours = (fields[::-1] + [0, 0])[:3]
    try:
        return (
            int(days) * SECONDS_PER_DAY
            + hours * SECONDS_PER_HOUR
            + minutes * SECONDS_PER_MINUTE
            + seconds
        )
    except ValueError as error:
        raise ValueError(f"Invalid Slurm duration: {time_string!r}") from error


def _parse_memory_string(memory_string: str, cores: int, nodes: int) -> int:
    """Return the number of bytes represented by a Slurm memory field."""
    if not memory_string:
        return 0

    match = MEMORY_PATTERN.fullmatch(memory_string)
    if match is None:
        raise ValueError(f"Invalid Slurm memory value: {memory_string!r}")

    result = int(match["amount"]) * 2 ** MEMORY_EXPONENTS[match["unit"]]
    if match["scope"] == "c":
        return result * cores
    if match["scope"] == "n":
        return result * nodes
    return result


def _call_sacct(job_id: str, *, include_header: bool = False) -> str:
    """Run ``sacct`` for one job and return its parsable output."""
    result = subprocess.run(
        [
            "sacct",
            f"--format={','.join(SLURM_SACCT_COLS)}",
            "--parsable2",
            "--jobs",
            job_id,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    if include_header:
        return result.stdout
    return "\n".join(result.stdout.splitlines()[1:])


def _call_sacct_batch(job_ids: Sequence[str]) -> str:
    """Return combined ``sacct`` output for the supplied job IDs."""
    if not job_ids:
        return ""

    outputs = [_call_sacct(job_ids[0], include_header=True)]
    outputs.extend(_call_sacct(job_id) for job_id in job_ids[1:])
    return "\n".join(line for output in outputs for line in output.splitlines())


def _accounted_time(value: str) -> int | None:
    if value.lower() in ("", "unknown", "unlimited", "partition_limit"):
        return None
    return _seconds(value)


def _accounted_memory(value: str, cores: int | None, nodes: int | None) -> int | None:
    if (
        not value
        or (value.endswith("c") and cores is None)
        or (value.endswith("n") and nodes is None)
    ):
        return None
    return _parse_memory_string(value, cores or 0, nodes or 0)


def get_jobs_from_string(
    sacct_output: str, *, include_incomplete: bool = False
) -> Iterator[Job]:
    """Yield primary jobs and any usage available from their batch steps.

    Slurm can emit additional step records (such as ``.extern``); those are
    ignored. Array-task records retain the previous behaviour and are skipped.
    """
    rows = [line.split("|") for line in sacct_output.splitlines() if line]
    if not rows:
        return

    columns = tuple(rows[0])
    if columns != SLURM_SACCT_COLS:
        raise ValueError(
            f"Unexpected sacct columns: {columns!r}; expected {SLURM_SACCT_COLS!r}"
        )

    records: dict[str, dict[str, str]] = {}
    for row in rows[1:]:
        if len(row) != len(columns):
            raise ValueError(f"Malformed sacct row with {len(row)} columns: {row!r}")
        record = dict(zip(columns, row, strict=True))
        job_id = record["JobID"]
        if JOB_ID_PATTERN.fullmatch(job_id) and (
            include_incomplete or record["State"] == "COMPLETED"
        ):
            records[job_id] = record

    for job_id, record in records.items():
        if job_id.endswith(".batch"):
            continue
        batch_record = records.get(f"{job_id}.batch", {})
        if not include_incomplete and not batch_record:
            continue

        # Slurm can append "by <uid>" or a truncation marker to the state.
        state = record["State"].partition(" ")[0].rstrip("+")
        cores = int(record["NCPUS"]) if record["NCPUS"] else None
        nodes = int(record["NNodes"]) if record["NNodes"] else None
        elapsed = _accounted_time(record["Elapsed"])
        cpu_time = _accounted_time(record["TotalCPU"])
        # Accounting can report zero before a job starts or before it records usage.
        if state in ("RUNNING", "COMPLETING", "SUSPENDED", "STOPPED"):
            cpu_time = cpu_time or None
        elif not batch_record and elapsed == 0 and state != "COMPLETED":
            elapsed = None
            cpu_time = cpu_time or None

        yield Job(
            name=record["JobName"],
            cores=cores,
            nodes=nodes,
            used_walltime=elapsed,
            allocated_time_per_core=_accounted_time(record["Timelimit"]),
            used_cpu_time=cpu_time,
            allocated_memory=_accounted_memory(record["ReqMem"], cores, nodes),
            used_memory=_accounted_memory(batch_record.get("MaxRSS", ""), cores, nodes),
            job_id=job_id,
            state=state,
        )


def get_jobs(
    job_ids: Iterable[str], *, include_incomplete: bool = False
) -> Iterator[Job]:
    """Return accounting records for the supplied Slurm job IDs."""
    job_id_list = list(job_ids)
    if not job_id_list:
        return iter(())
    return get_jobs_from_string(
        _call_sacct_batch(job_id_list), include_incomplete=include_incomplete
    )
