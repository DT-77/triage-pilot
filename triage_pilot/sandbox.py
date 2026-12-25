"""Runs a project's tests in a container that can do as little as possible.

The code of a strange project cannot be trusted, and neither can a fix written by a model.
So the container has no network, no way to change your files and no special rights, and it
is gone after every run.
"""

from __future__ import annotations

import fnmatch
import json
import os
import secrets
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = "triage-pilot-sandbox"
MAX_PROJECT_BYTES = 50_000_000
MAX_OUTPUT_BYTES = 2_000_000
OUTCOMES = {"passed", "failed", "skipped", "error"}

SKIP_FOLDERS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".nox"}
# Files that usually hold passwords or keys never go near the sandbox or the model.
PRIVATE = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.kdbx", "id_rsa*", "id_ed25519*",
           ".netrc", ".npmrc", ".pypirc")


class SandboxError(Exception):
    """The sandbox itself could not be used. The message says what to do."""


@dataclass(frozen=True)
class Run:
    outcomes: dict[str, str] = field(default_factory=dict)  # test name: passed, failed, skipped or error
    output: str = ""
    problem: str = ""  # why the tests did not finish


def project_files(project: Path) -> Iterator[Path]:
    """Every file worth copying. Links are left out, because they can point outside the project."""
    for folder, folders, names in os.walk(project):
        here = Path(folder)
        folders[:] = sorted(f for f in folders
                            if f not in SKIP_FOLDERS and not (here / f).is_symlink() and not (here / f).is_junction())
        for name in sorted(names):
            path = here / name
            if not path.is_symlink() and not any(fnmatch.fnmatch(name.lower(), p) for p in PRIVATE):
                yield path


def copy_project(project: Path, copy: Path) -> None:
    copy.mkdir()
    copy.chmod(0o755)  # the sandbox runs as another user, who has to be able to read this
    size = 0
    for source in project_files(project):
        data = source.read_bytes()
        size += len(data)
        if size > MAX_PROJECT_BYTES:
            raise SandboxError(f"The project is larger than {MAX_PROJECT_BYTES // 1_000_000} MB.")
        target = copy
        for part in source.relative_to(project).parts[:-1]:
            target /= part
            if not target.exists():
                target.mkdir()
                target.chmod(0o755)
        target /= source.name
        target.write_bytes(data)
        target.chmod(0o644)


class Sandbox:
    def __init__(self, image: str = IMAGE, seconds: int = 60) -> None:
        self.image = image
        self.seconds = seconds

    def check(self) -> None:
        """Find out early whether the sandbox can be used."""
        if _docker("version", "--format", "{{.Server.Version}}").returncode != 0:
            raise SandboxError("Docker is not running. Start Docker and try again.")
        if _docker("image", "inspect", self.image).returncode != 0:
            how = "Run this once: triage-pilot --setup" if self.image == IMAGE else "Build it first."
            raise SandboxError(f"There is no Docker image called {self.image}. {how}")

    def command(self, copy: Path, name: str) -> list[str]:
        return [
            "docker", "run", "--rm", "--init", "--name", name, "--pull", "never",
            "--network", "none",
            "--read-only",
            "--tmpfs", "/work:rw,nosuid,nodev,size=256m,mode=1777",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
            "--mount", f'type=bind,"source={copy}",target=/project,readonly',
            "--mount", f'type=bind,"source={copy.parent / "inside.py"}",target=/inside.py,readonly',
            "--user", "65534:65534",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--memory", "512m", "--memory-swap", "512m",
            "--cpus", "1",
            "--pids-limit", "128",
            "--log-driver", "none",
            "--env", "HOME=/tmp", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--entrypoint", "python", self.image, "/inside.py",
        ]

    def run(self, project: Path, changes: dict[str, bytes] | None = None) -> Run:
        """Run all tests on a copy of the project, with some files changed."""
        with tempfile.TemporaryDirectory(prefix="triage-pilot-", ignore_cleanup_errors=True) as folder:
            copy = Path(folder).resolve() / "project"
            copy_project(project, copy)
            for path, data in (changes or {}).items():
                (copy / path).write_bytes(data)
            inside = copy.parent / "inside.py"
            inside.write_bytes((HERE / "inside.py").read_bytes())
            inside.chmod(0o644)
            return self._run(copy)

    def _run(self, copy: Path) -> Run:
        name = f"triage-pilot-{secrets.token_hex(8)}"
        process = subprocess.Popen(self.command(copy, name), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        too_slow = threading.Event()

        def stop() -> None:
            too_slow.set()
            _docker("rm", "--force", name)

        timer = threading.Timer(self.seconds, stop)
        timer.start()
        try:
            data = process.stdout.read(MAX_OUTPUT_BYTES)
            if len(data) < MAX_OUTPUT_BYTES:
                process.wait()
        finally:
            timer.cancel()
            if process.poll() is None:  # too much output, or Ctrl+C
                # First stop listening. Docker cannot remove a container while its output is stuck.
                process.kill()
                _docker("rm", "--force", name)
            process.stdout.close()
        return self._read(data, process.wait(), too_slow.is_set())

    def _read(self, data: bytes, code: int, too_slow: bool) -> Run:
        text = data.decode("utf-8", "replace").strip()
        if too_slow:
            return Run(problem=f"The tests took longer than {self.seconds} seconds.")
        if code in (125, 126, 127):
            raise SandboxError(f"Docker could not start the sandbox: {text[-500:]}")
        try:
            answer = json.loads(text.splitlines()[-1])
            outcomes = {str(k): v for k, v in answer["outcomes"].items() if v in OUTCOMES}
            return Run(outcomes, str(answer["output"]))
        except (IndexError, KeyError, TypeError, ValueError, AttributeError):
            reason = "They ran out of memory." if code == 137 else "Something ended them early."
            return Run(output=text[-2000:], problem=f"The tests did not finish. {reason}")


def _docker(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], capture_output=True, timeout=30)
    except FileNotFoundError:
        raise SandboxError("Docker is not installed. The sandbox needs it.") from None
    except subprocess.TimeoutExpired:
        raise SandboxError("Docker does not answer. Restart it and try again.") from None


def setup() -> int:
    """Build the sandbox. This is the only step that downloads anything."""
    return subprocess.run(["docker", "build", "--tag", IMAGE, str(HERE / "image")]).returncode
