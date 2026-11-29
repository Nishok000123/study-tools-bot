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


async def download_to(msg, workdir: str, name: str) -> str:
    """Download a message's file into workdir and return the path on disk.

    Pyrogram usually honours file_name, but not always (some client builds and
    odd file names end up elsewhere), so verify the file exists and recover
    instead of handing a missing path to the PDF/zip code.
    """
    target = os.path.join(workdir, safe_name(name))
    got = await msg.download(file_name=target)
    path = str(got) if got else target
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path

    # Fallback 1: same file name in the current working directory
    alt = os.path.join(os.getcwd(), os.path.basename(target))
    if os.path.isfile(alt) and os.path.getsize(alt) > 0:
        return alt

    # Fallback 2: whatever the client actually wrote into this job's temp dir
    try:
        leftovers = [
            os.path.join(workdir, f)
            for f in os.listdir(workdir)
            if os.path.isfile(os.path.join(workdir, f))
        ]
    except OSError:
        leftovers = []
    real = [p for p in leftovers if os.path.getsize(p) > 0]
    if len(real) == 1:
        return real[0]

    raise RuntimeError(
        f"Download finished but the file is missing ({safe_name(name)}); "
        f"temp dir contains: {[os.path.basename(p) for p in leftovers] or 'nothing'}"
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
