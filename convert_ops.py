"""Document conversion (LibreOffice headless) and image compression."""
import glob
import os
import subprocess

import utils


def to_pdf(src: str, outdir: str) -> str:
    """Convert any document LibreOffice understands (doc/xlsx/pptx/epub/md/html) to PDF."""
    os.makedirs(outdir, exist_ok=True)
    subprocess.run(
        [
            "soffice", "--headless", "--norestore", "--convert-to", "pdf",
            "--outdir", outdir, src,
        ],
        check=True, capture_output=True, timeout=900,
    )
    pattern = os.path.join(outdir, utils.stem_of(src) + ".pdf")
    matches = glob.glob(pattern) or glob.glob(os.path.join(outdir, "*.pdf"))
    if not matches:
        raise ValueError(
            "Conversion failed — format may be unsupported or the file corrupted."
        )
    return matches[0]


def compress_image(src: str, out: str, quality: int = 70) -> str:
    """Re-encode as optimized JPEG. quality: 1-95 (higher = better/larger)."""
    from PIL import Image

    with Image.open(src) as img:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.save(out, "JPEG", quality=quality, optimize=True)
    return out


def image_info(src: str) -> str:
    from PIL import Image

    with Image.open(src) as img:
        return f"{img.width}x{img.height} {img.mode}"
