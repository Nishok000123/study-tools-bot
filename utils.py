"""Small shared helpers."""
import asyncio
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


def _nonempty(path: str) -> bool:
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


async def download_to(msg, workdir: str, name: str, attempts: int = 3) -> str:
    """Download a message's file into workdir and return the path on disk.

    Pyrogram's download silently returns None when the transfer fails mid-way
    (it swallows the exception in handle_download), which used to surface later
    as FileNotFoundError inside the PDF code. So: retry, verify, fall back to
    whatever landed on disk, and finally raise an error that says what happened.
    """
    target = os.path.join(workdir, safe_name(name))
    last_path = target
    for attempt in range(1, attempts + 1):
        got = await msg.download(file_name=target)
        path = str(got) if got else target
        if _nonempty(path):
            return path

        # Fallback 1: same file name in the current working directory
        alt = os.path.join(os.getcwd(), os.path.basename(target))
        if _nonempty(alt):
            return alt

        # Fallback 2: whatever the client actually wrote into this job's temp dir
        try:
            leftovers = [
                os.path.join(workdir, f)
                for f in os.listdir(workdir)
                if _nonempty(os.path.join(workdir, f))
            ]
        except OSError:
            leftovers = []
        if len(leftovers) == 1:
            return leftovers[0]

        last_path = path
        if attempt < attempts:
            await asyncio.sleep(2 * attempt)

    try:
        seen = os.listdir(workdir)
    except OSError:
        seen = []
    raise RuntimeError(
        f"Download failed after {attempts} attempts: {safe_name(name)} "
        f"(expected at {last_path}; temp dir contains: {seen or 'nothing'})"
    )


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
