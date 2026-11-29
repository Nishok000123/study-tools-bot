"""PDF operations: compress, merge, split, pages, unlock, watermark, text."""
import os
import subprocess

import pikepdf
from pypdf import PdfReader, PdfWriter

import utils

# Ghostscript quality presets: higher dpi = better quality, bigger file
_GS_SETTINGS = {
    "low": "/screen",      # ~72 dpi, smallest output
    "medium": "/ebook",    # ~150 dpi, good balance
    "high": "/printer",    # ~300 dpi, near-original quality
}


def _page_ranges(spec: str, total: int) -> list:
    """'1-5,8,11-13' -> sorted list of 1-based page numbers."""
    pages = set()
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise ValueError(f"Bad range: '{part}'. Use e.g. 1-5,8,11-13")
            lo, hi = int(a), int(b)
            if lo > hi:
                lo, hi = hi, lo
            pages.update(range(lo, hi + 1))
        elif part.isdigit():
            pages.add(int(part))
        else:
            raise ValueError(f"Bad page spec: '{part}'. Use e.g. 1-5,8,11-13")
    bad = [p for p in pages if p < 1 or p > total]
    if bad:
        raise ValueError(f"Pages {bad} out of range — document has {total} pages")
    return sorted(pages)


def page_count(src: str) -> int:
    return len(PdfReader(src).pages)


# ---------------------------------------------------------------- compress ----
def compress(src: str, out: str, level: str = "medium") -> str:
    """Ghostscript re-encode; falls back to pikepdf if gs fails or grows the file."""
    setting = _GS_SETTINGS.get(level, _GS_SETTINGS["medium"])
    try:
        subprocess.run(
            [
                "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5",
                f"-dPDFSETTINGS={setting}", "-dNOPAUSE", "-dQUIET", "-dBATCH",
                f"-sOutputFile={out}", src,
            ],
            check=True, capture_output=True, timeout=600,
        )
        if os.path.getsize(out) and os.path.getsize(out) < os.path.getsize(src):
            return out
    except Exception:
        pass
    # Fallback: lossless structural optimization
    with pikepdf.open(src) as pdf:
        pdf.save(out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    return out


# ------------------------------------------------------------------- merge ----
def merge(srcs: list, out: str) -> str:
    writer = PdfWriter()
    for s in srcs:
        writer.append(s)
    with open(out, "wb") as f:
        writer.write(f)
    return out


# ------------------------------------------------------------------- split ----
def split_ranges(src: str, spec: str, out: str) -> str:
    """Extract only the listed pages into a new PDF."""
    reader = PdfReader(src)
    pages = _page_ranges(spec, len(reader.pages))
    writer = PdfWriter()
    for p in pages:
        writer.add_page(reader.pages[p - 1])
    with open(out, "wb") as f:
        writer.write(f)
    return out


def split_every(src: str, every: int, workdir: str) -> list:
    """Split into chunks of N pages each. Returns list of output paths."""
    reader = PdfReader(src)
    total = len(reader.pages)
    every = max(1, min(every, total))
    outs = []
    for start in range(0, total, every):
        writer = PdfWriter()
        for p in range(start, min(start + every, total)):
            writer.add_page(reader.pages[p])
        end = min(start + every, total)
        out = os.path.join(workdir, f"part_{start + 1:04d}-{end:04d}.pdf")
        with open(out, "wb") as f:
            writer.write(f)
        outs.append(out)
    return outs


# ------------------------------------------------------- delete/rotate/reorder
def delete_pages(src: str, spec: str, out: str) -> str:
    reader = PdfReader(src)
    drop = set(_page_ranges(spec, len(reader.pages)))
    writer = PdfWriter()
    for i, page in enumerate(reader.pages, start=1):
        if i not in drop:
            writer.add_page(page)
    with open(out, "wb") as f:
        writer.write(f)
    return out


def rotate_pages(src: str, spec: str, degrees: int, out: str) -> str:
    """Rotate the listed pages by ±90/180/270."""
    reader = PdfReader(src)
    targets = set(_page_ranges(spec, len(reader.pages)))
    writer = PdfWriter()
    for i, page in enumerate(reader.pages, start=1):
        if i in targets:
            page.rotate(degrees)
        writer.add_page(page)
    with open(out, "wb") as f:
        writer.write(f)
    return out


def reorder_pages(src: str, spec: str, out: str) -> str:
    """New page order given as full list, e.g. '3,1,2' or '1-5,2,4'."""
    reader = PdfReader(src)
    order = _page_ranges(spec, len(reader.pages))
    if len(order) != len(reader.pages):
        raise ValueError(
            f"Reorder needs ALL {len(reader.pages)} pages exactly once "
            f"(you gave {len(order)})."
        )
    writer = PdfWriter()
    for p in order:
        writer.add_page(reader.pages[p - 1])
    with open(out, "wb") as f:
        writer.write(f)
    return out


# ------------------------------------------------------------- pdf <-> images
def pdf_to_images(src: str, workdir: str, dpi: int = 150) -> list:
    out_base = os.path.join(workdir, "page")
    subprocess.run(
        ["pdftoppm", "-png", "-r", str(dpi), src, out_base],
        check=True, capture_output=True, timeout=900,
    )
    files = sorted(
        f for f in os.listdir(workdir)
        if f.startswith("page") and f.endswith(".png")
    )
    return [os.path.join(workdir, f) for f in files]


def images_to_pdf(srcs: list, out: str) -> str:
    from PIL import Image
    imgs = []
    for s in srcs:
        img = Image.open(s)
        if img.mode != "RGB":
            img = img.convert("RGB")
        imgs.append(img)
    if not imgs:
        raise ValueError("No images found")
    imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:])
    for img in imgs:
        img.close()
    return out


# --------------------------------------------------------------- pdf -> text
def pdf_to_text(src: str, out: str) -> str:
    reader = PdfReader(src)
    parts = []
    for i, page in enumerate(reader.pages, start=1):
        t = (page.extract_text() or "").strip()
        if t:
            parts.append(f"--- Page {i} ---\n{t}")
    text = "\n\n".join(parts)
    if not text.strip():
        raise ValueError("No extractable text found (the PDF may be pure images).")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    return out


def extract_text(src: str) -> str:
    """Returns the text content directly (for AI features)."""
    tmp = src + ".txt"
    pdf_to_text(src, tmp)
    with open(tmp, "r", encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------- unlock ----
def unlock(src: str, out: str, password: str = None) -> str:
    """Strip permission restrictions (owner-password: no-print/no-copy flags).

    Cannot and will not crack open-passwords — if the file needs a password
    just to open, you must supply it.
    """
    try:
        with pikepdf.open(src, password=password or "") as pdf:
            pdf.save(out)
    except pikepdf.PasswordError:
        raise ValueError(
            "This PDF needs an open-password to read. Send /unlock <password> "
            "with the password if you own this file."
        )
    return out


# ----------------------------------------------------------------- watermark ----
def watermark(src: str, text: str, out: str) -> str:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    reader = PdfReader(src)
    w = float(reader.pages[0].mediabox.width)
    h = float(reader.pages[0].mediabox.height)
    c = canvas.Canvas(buf, pagesize=(w, h))
    font_size = max(6, min(w, h) / 12)
    c.setFont("Helvetica", font_size)
    c.setFillColorRGB(0.75, 0.75, 0.75, alpha=0.45)
    c.saveState()
    c.translate(w / 2, h / 2)
    c.rotate(45)
    c.drawCentredString(0, 0, text)
    c.restoreState()
    c.showPage()
    c.save()
    buf.seek(0)

    wm_reader = PdfReader(buf)
    writer = PdfWriter()
    for page in reader.pages:
        page.merge_page(wm_reader.pages[0])
        writer.add_page(page)
    with open(out, "wb") as f:
        writer.write(f)
    return out
