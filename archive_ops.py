"""Archive operations: extract (zip/7z/rar/tar), create zip, split files."""
import os
import subprocess
import tarfile
import zipfile


def _safe_zip_members(zf: zipfile.ZipFile, outdir: str) -> list:
    """Return members that don't escape the output dir (zip-slip guard)."""
    safe = []
    out_root = os.path.abspath(outdir)
    for info in zf.infolist():
        target = os.path.abspath(os.path.join(outdir, info.filename))
        if target == out_root or not target.startswith(out_root + os.sep):
            continue
        safe.append(info)
    return safe


def _extract_zip(src: str, outdir: str) -> None:
    with zipfile.ZipFile(src) as zf:
        for info in _safe_zip_members(zf, outdir):
            zf.extract(info, outdir)


def _extract_tar(src: str, outdir: str) -> None:
    with tarfile.open(src) as tf:
        try:
            tf.extractall(outdir, filter="data")  # Python >= 3.12 style safety
        except TypeError:
            for m in tf.getmembers():
                if os.path.abspath(os.path.join(outdir, m.name)).startswith(
                    os.path.abspath(outdir) + os.sep
                ):
                    tf.extract(m, outdir)


def _extract_7z(src: str, outdir: str) -> None:
    subprocess.run(
        ["7z", "x", "-y", f"-o{outdir}", src],
        check=True, capture_output=True, timeout=1800,
    )


def extract(src: str, outdir: str) -> int:
    """Extract by extension. Returns number of files extracted."""
    name = os.path.basename(src).lower()
    if name.endswith(".zip"):
        _extract_zip(src, outdir)
    elif name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        _extract_tar(src, outdir)
    else:  # 7z, rar, and anything else 7z can handle
        _extract_7z(src, outdir)
    count = 0
    for _root, _dirs, files in os.walk(outdir):
        count += len(files)
    return count


def create_zip(srcs: list, out: str) -> str:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for s in srcs:
            zf.write(s, arcname=os.path.basename(s))
    return out


def list_contents(src: str) -> str:
    """Short listing of an archive (up to 40 entries)."""
    name = os.path.basename(src).lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(src) as zf:
            names = zf.namelist()
    else:
        r = subprocess.run(
            ["7z", "l", "-ba", src], capture_output=True, text=True, timeout=300
        )
        lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
        names = [l.split()[-1] for l in lines[-40:]] if r.returncode == 0 else []
    if len(names) > 40:
        return "\n".join(names[:40]) + f"\n… and {len(names) - 40} more"
    return "\n".join(names) if names else "(empty or unreadable archive)"


def split_file(src: str, outdir: str, part_mb: int) -> list:
    """Split into raw byte chunks of part_mb MB: file.ext.001, .002, ..."""
    part_bytes = max(1, part_mb) * 1024 * 1024
    base = os.path.join(outdir, os.path.basename(src))
    outs = []
    with open(src, "rb") as f:
        idx = 1
        while True:
            chunk = f.read(part_bytes)
            if not chunk:
                break
            out = f"{base}.{idx:03d}"
            with open(out, "wb") as w:
                w.write(chunk)
            outs.append(out)
            idx += 1
    return outs
