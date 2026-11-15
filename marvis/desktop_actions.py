"""Local desktop actions on paths already selected by a task."""

from pathlib import Path
import subprocess
import sys


class DirectoryRevealError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def finder_available() -> bool:
    return sys.platform == "darwin"


def reveal_directory(source_dir: str | Path) -> None:
    """Select the existing task directory in Finder; never invoke a shell."""
    if not finder_available():
        raise DirectoryRevealError("desktop_reveal_unavailable")
    if not str(source_dir or "").strip():
        raise DirectoryRevealError("task_source_directory_unavailable")
    try:
        directory = Path(source_dir).resolve(strict=True)
        if not directory.is_dir():
            raise OSError("not a directory")
    except (OSError, TypeError, ValueError) as exc:
        raise DirectoryRevealError("task_source_directory_unavailable") from exc
    try:
        subprocess.run(
            ["/usr/bin/open", "-R", str(directory)],
            check=True,
            timeout=5,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DirectoryRevealError("desktop_reveal_failed") from exc
