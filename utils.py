"""Small shared helpers."""
import os
import shutil
import tempfile

import config


def authorized(user_id: int) -> bool:
    """True if the user may use the bot (open access when no allowlist set)."""
    if not config.ALLOWED_USER_IDS:
        return True
    return user_id in config.ALLOWED_USER_IDS


def new_workdir() -> str:
    """Fresh temp dir for one job."""
    return tempfile.mkdtemp(prefix="stb_")


def cleanup(workdir: str) -> None:
    shutil.rmtree(workdir, ignore_errors=True)


def size_ok(path: str) -> bool:
    return os.path.getsize(path) <= config.MAX_FILE_MB * 1024 * 1024


def safe_name(name: str, default: str = "file") -> str:
    name = os.path.basename(name or "").strip()
    return (name[:100] or default)


def stem_of(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"
