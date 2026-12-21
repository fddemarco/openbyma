"""Loads started from the admin app, run as executions of the run job (``RUN_JOB``).

Each execution restores the snapshot, runs one pipeline run or the daily chain, and publishes
the snapshot again (``scripts.run_job``). Google stops it at the job's task timeout, and the
admin app scaling to zero can't cut it short.
"""

from typing import Protocol


class JobRunner(Protocol):
    def start(self, args: list[str] | None = None, env: dict[str, str] | None = None) -> str: ...

    def active_executions(self) -> list[str]: ...


class RunJob:
    """The run job, and the other jobs that write the snapshot (the weekly job): only one
    execution of any of them may run at a time, since the last one to publish wins."""

    def __init__(self, job: JobRunner, others: list[JobRunner] | None = None) -> None:
        self.job = job
        self.others = others or []

    def active_executions(self) -> list[str]:
        return [name for job in [self.job, *self.others] for name in job.active_executions()]

    def start_run(self, run_id: int) -> str:
        return self.job.start(args=["run", str(run_id)])

    def start_chain(self) -> str:
        return self.job.start(args=["chain"])
