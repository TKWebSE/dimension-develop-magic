"""CLI で動く AI を、core の Agent として使えるようにする共通の窓口(アダプタ)。"""
from pathlib import Path

from dimension_magic.core.ports import AgentRun, StartFailed
from dimension_magic.core.status import Stage

from .process import ProcessJob, launch_process


class _Job:
    """ProcessJob を core の AgentJob(AgentRun を返す)に合わせる。"""

    def __init__(self, job: ProcessJob):
        self._job = job

    def wait(self) -> AgentRun:
        r = self._job.wait()
        return AgentRun(r.kind, r.output, r.seconds)   # 起動後なので kind は ok / failed / timeout

    def kill(self) -> None:
        self._job.kill()


class CliAgent:
    """工程ごとのコマンドで AI を起動する。commands に無い工程は default を使う。"""

    def __init__(self, default: tuple[str, ...], commands: dict[Stage, tuple[str, ...]] | None = None):
        self._default, self._commands = default, commands or {}

    def launch(self, stage: Stage, prompt: str, cwd: Path, timeout_seconds: int) -> _Job:
        try:
            return _Job(launch_process(self._commands.get(stage, self._default), prompt, cwd, timeout_seconds))
        except OSError as e:
            raise StartFailed(str(e)) from e
