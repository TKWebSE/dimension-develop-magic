"""Codex を core の Agent として使えるようにする窓口(アダプタ)。"""
from pathlib import Path

from dimension_magic.core.ports import AgentRun, StartFailed

from .launcher import DEFAULT_COMMAND, CodexJob, launch_codex


class _Job:
    """CodexJob を core の AgentJob(AgentRun を返す)に合わせる。"""

    def __init__(self, job: CodexJob):
        self._job = job

    def wait(self) -> AgentRun:
        r = self._job.wait()
        return AgentRun(r.kind, r.output, r.seconds)   # 起動後なので kind は ok / failed / timeout

    def kill(self) -> None:
        self._job.kill()


class CodexAgent:
    """第1版の AI は Codex のみ(docs/requirements.md)。"""

    def __init__(self, command: tuple[str, ...] = DEFAULT_COMMAND):
        self._command = command

    def launch(self, prompt: str, cwd: Path, timeout_seconds: int) -> _Job:
        try:
            return _Job(launch_codex(prompt, cwd, timeout_seconds, self._command))
        except OSError as e:
            raise StartFailed(str(e)) from e
