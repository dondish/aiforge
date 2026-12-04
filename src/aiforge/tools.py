"""Running git, APM and Copier."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .errors import AiforgeError


def _apm_executable() -> str:
    """APM installed beside aiforge (its pinned dependency) wins over one on PATH."""
    scripts = Path(sys.executable).parent
    for name in ("apm.exe", "apm"):
        if (scripts / name).is_file():
            return str(scripts / name)
    found = shutil.which("apm")
    if not found:
        raise AiforgeError("APM isn't installed (it comes with aiforge: reinstall aiforge)")
    return found


def _tail(text: str, lines: int = 25) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def apm(args: list[str], cwd: Path) -> str:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    r = subprocess.run([_apm_executable(), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        raise AiforgeError(f"`apm {' '.join(args)}` failed:\n{_tail(out)}")
    return out


def git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise AiforgeError(f"`git {' '.join(args)}` failed: {_tail(r.stderr or r.stdout, 5)}")
    return r


def is_repo(path: Path) -> bool:
    return git(["rev-parse", "--is-inside-work-tree"], path, check=False).returncode == 0


def changed_files(path: Path) -> list[str]:
    """Files git sees as new, changed or deleted, as `XY path` lines."""
    if not is_repo(path):
        return []
    out = git(["status", "--porcelain", "--untracked-files=all"], path).stdout
    return [line for line in out.splitlines() if line.strip()]


def copier_copy(src: str, dst: Path, data: dict, ref: str, only_missing: bool = False) -> None:
    import copier

    try:
        copier.run_copy(src, dst, data=data, vcs_ref=ref, defaults=True, quiet=True, unsafe=False,
                        skip_if_exists=["**", "**/.*", ".*"] if only_missing else (), overwrite=False)
    except Exception as e:  # Copier raises many kinds; the message is what matters
        raise AiforgeError(f"the template {src}@{ref} couldn't be applied: {e}") from e


def copier_update(dst: Path, ref: str) -> None:
    import copier

    try:
        copier.run_update(dst, vcs_ref=ref, defaults=True, overwrite=True, skip_answered=True, quiet=True,
                          unsafe=False, conflict="inline")
    except Exception as e:
        raise AiforgeError(f"updating the template to {ref} failed: {e}") from e
