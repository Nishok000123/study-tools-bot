"""All Telegram command/callback handlers for StudyToolsBot."""
import asyncio
import os
import time

from pyrogram import filters
from pyrogram.handlers import CallbackQueryHandler, MessageHandler
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import ai
import archive_ops
import cards
import config
import convert_ops
import pdf_ops
import utils

# ------------------------------------------------------------------ state ----
baskets = {}    # user_id -> [source Message, ...]
pending = {}    # user_id -> {"action": str, "chat_id": int, "msg_id": int}
_rate = {}      # user_id -> [timestamps]
RATE_JOBS = 20
RATE_WINDOW = 3600

HELP_TEXT = """📚 <b>StudyToolsBot</b> — your study file workbench.

<b>PDF</b> (reply to a PDF)
<code>/pdf</code> — open the PDF tool menu (compress, merge handled via basket, split, extract, delete, rotate, reorder, → images, → text, unlock, watermark)

<b>Archives</b>
<code>/add</code> — reply to files to add them to your basket
<code>/zip</code> — pack everything in your basket into one zip
<code>/basket</code> / <code>/clear</code> — view / empty the basket
<code>/unzip</code> — reply to a zip/7z/rar/tar to extract
<code>/splitfile 200</code> — reply to a file, split into 200 MB parts

<b>Conversion</b>
<code>/convert</code> — reply to doc/xlsx/pptx/epub/md/html → PDF
<code>/imgc 70</code> — reply to an image, compress (quality 1-95)

<b>AI study tools</b> (reply to a PDF or .txt)
<code>/cards 20</code> — generate Anki flashcards (.apkg)
<code>/summary</code> — high-yield revision summary
<code>/quiz 15</code> — MCQ practice test + answer key
<code>/provider</code> — show/switch free AI provider

<b>Page specs</b> use the format <code>1-5,8,11-13</code>.
Multi-AI fallback is automatic — no key needed for every provider."""

MENU_HELP = """Send me the page spec, e.g. <code>1-5,8,11-13</code>.
/cancel to abort."""


# ------------------------------------------------------------- filters ----
async def _auth(flt, client, m):
    u = m.from_user
    return bool(u) and utils.authorized(u.id)


AUTH = filters.create(_auth)


async def _has_pending(flt, client, m):
    u = m.from_user
    return bool(u) and u.id in pending and bool(m.text) and not m.text.startswith("/")


PENDING = filters.create(_has_pending)


# ------------------------------------------------------------- helpers ----
def rate_ok(uid: int) -> bool:
    now = time.time()
    lst = [t for t in _rate.get(uid, []) if now - t < RATE_WINDOW]
    if len(lst) >= RATE_JOBS:
        _rate[uid] = lst
        return False
    lst.append(now)
    _rate[uid] = lst
    return True


def _media_of(msg):
    """Returns (name, size) of a message's media, or None."""
    for attr in ("document", "video", "audio", "voice", "animation"):
        m = getattr(msg, attr, None)
        if m:
            name = getattr(m, "file_name", None) or f"{attr}.bin"
            return name, m.file_size or 0
    if getattr(msg, "photo", None):
        return "photo.jpg", msg.photo.file_size or 0
    return None


async def run_job(status, coro_fn):
    """Run a blocking processing step off the event loop."""
    await status.edit_text("⚙️ Processing…")
    return await asyncio.to_thread(coro_fn)


async def send_result(client, chat_id, out_paths, caption, status):
    if not out_paths:
        await status.edit_text("❌ Produced no output.")
        return
    if len(out_paths) == 1:
        await client.send_document(
            chat_id, document=out_paths[0],
            file_name=os.path.basename(out_paths[0]), caption=caption,
        )
    elif len(out_paths) <= 20:
        for p in out_paths:
            await client.send_document(
                chat_id, document=p, file_name=os.path.basename(p), caption=caption
            )
    else:
        await status.edit_text(f"📦 {len(out_paths)} files — packing into one zip…")
        zip_path = out_paths[0] + ".zip"
        await asyncio.to_thread(archive_ops.create_zip, out_paths, zip_path)
        await client.send_document(
            chat_id, document=zip_path,
            file_name=os.path.basename(zip_path), caption=caption,
        )
    await status.edit_text("✅ Done.")


async def ai_material_text(msg, workdir) -> str:
    """Extract text for AI features from a replied document."""
    media = _media_of(msg)
    if not media:
        raise ValueError("Reply to a PDF or .txt document.")
    name, size = media
    if size and size > config.MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f"File larger than {config.MAX_FILE_MB} MB limit.")
    path = os.path.join(workdir, utils.safe_name(name))
    await msg.download(file_name=path)
    lower = path.lower()
    if lower.endswith(".pdf"):
        text = await asyncio.to_thread(pdf_ops.extract_text, path)
    elif lower.endswith((".txt", ".md")):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    else:
        raise ValueError("AI tools support PDF and .txt/.md files.")
    if not text.strip():
        raise ValueError("No readable text found in that file.")
    return text[: config.MAX_TEXT_CHARS]


# ================================================================ commands ====
async def cmd_start(client, m):
    await m.reply_text(HELP_TEXT, disable_web_page_preview=True)


async def cmd_help(client, m):
    await m.reply_text(HELP_TEXT, disable_web_page_preview=True)


async def cmd_provider(client, m):
    if not rate_ok(m.from_user.id):
        await m.reply_text("⏳ Rate limit hit — try again in a bit.")
        return
    names = ai.provider_status()
    if not names:
        await m.reply_text(
            "❌ No AI provider configured.\n"
            "Set at least one of these in .env:\n"
            "• GEMINI_API_KEY (aistudio.google.com — free)\n"
            "• GROQ_API_KEY (console.groq.com — free)\n"
            "• OPENROUTER_API_KEY (openrouter.ai — free tier)"
        )
        return
    await m.reply_text(
        f"🤖 Active AI providers (fallback order):\n"
        f"{chr(10).join('• ' + n for n in names)}\n\n"
        "Requests automatically fall through if one fails."
    )


# ----------------------------------------------------------------- /pdf ----
async def cmd_pdf(client, m):
    src = m.reply_to_message
    if not src or not src.document or not (src.document.file_name or "").lower().endswith(".pdf"):
        await m.reply_text("↩️ Reply to a PDF file with /pdf.")
        return
    kb = pdf_menu_kb(m.chat.id, src.id)
    await m.reply_text(
        f"📄 <b>{utils.safe_name(src.document.file_name)}</b> — pick a tool:",
        reply_markup=kb,
    )


def pdf_menu_kb(chat_id, msg_id):
    p = lambda a: f"pdf:{chat_id}:{msg_id}:{a}"
    B = InlineKeyboardButton
    return InlineKeyboardMarkup([
        [B("📉 Low", callback_data=p("c:low")),
         B("📉 Medium", callback_data=p("c:med")),
         B("📉 High", callback_data=p("c:hi"))],
        [B("✂️ Split by ranges", callback_data=p("split")),
         B("📄 Split every N pages", callback_data=p("splitn"))],
        [B("📑 Extract pages", callback_data=p("extract")),
         B("🗑 Delete pages", callback_data=p("delete"))],
        [B("🔄 Rotate", callback_data=p("rotate")),
         B("🔀 Reorder", callback_data=p("reorder"))],
        [B("🖼 → PNG", callback_data=p("toimg")),
         B("📝 → Text", callback_data=p("totext"))],
        [B("🔓 Unlock", callback_data=p("unlock")),
         B("💧 Watermark", callback_data=p("watermark"))],
    ])


PROMPTS = {
    "split":    ("✂️ Send the page ranges to split into a new PDF.\n" + MENU_HELP),
    "extract":  ("📑 Send the pages to extract into a new PDF.\n" + MENU_HELP),
    "delete":   ("🗑 Send the pages to delete (rest is kept).\n" + MENU_HELP),
    "rotate":   ("🔄 Send pages + degrees, e.g. <code>1-3,7 90</code> (90/180/270).\n" + MENU_HELP),
    "reorder":  ("🔀 Send the NEW full order, e.g. <code>3,1,2,4</code> (all pages).\n" + MENU_HELP),
    "splitn":   ("📄 Send N — the PDF splits into parts of N pages each.\n" + MENU_HELP),
    "watermark":("💧 Send the watermark text.\n" + MENU_HELP),
    "unlock":   ("🔐 If the PDF needs an open-password, send it now — or send <code>-</code> "
                 "to try without one (works for owner-restricted PDFs).\n" + MENU_HELP),
}


async def on_pdf_callback(client, query):
    data = query.data.split(":", 1)[1]
    chat_id, msg_id, action = data.split(":", 2)
    chat_id, msg_id = int(chat_id), int(msg_id)
    uid = query.from_user.id
    if not rate_ok(uid):
        await query.answer("⏳ Rate limit — wait a bit.", show_alert=True)
        return

    if action in PROMPTS:
        pending[uid] = {"action": action, "chat_id": chat_id, "msg_id": msg_id}
        await query.message.reply_text(PROMPTS[action][0])
        await query.answer()
        return

    await query.answer()
    status = await query.message.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        src_msg = await client.get_messages(chat_id, msg_id)
        media = _media_of(src_msg)
        if not media:
            raise ValueError("Source message has no file.")
        name, size = media
        if size and size > config.MAX_FILE_MB * 1024 * 1024:
            raise ValueError(f"File over {config.MAX_FILE_MB} MB limit.")
        src = os.path.join(workdir, utils.safe_name(name))
        await src_msg.download(file_name=src)

        outs = []
        base = utils.stem_of(src)

        if action.startswith("c:"):
            level = {"c:low": "low", "c:med": "medium", "c:hi": "high"}[action]
            out = os.path.join(workdir, f"{base}_compressed.pdf")
            await run_job(status, lambda: pdf_ops.compress(src, out, level))
            before, after = os.path.getsize(src), os.path.getsize(out)
            saved = (1 - after / before) * 100 if before else 0
            await status.edit_text(f"⬆️ Uploading… (saved {saved:.0f}%)")
            await client.send_document(
                chat_id, document=out, file_name=os.path.basename(out),
                caption=f"Compressed ({level}): {utils.human_size(before)} → {utils.human_size(after)}",
            )
            await status.edit_text("✅ Done.")
            return

        if action == "toimg":
            imgs = await run_job(status, lambda: pdf_ops.pdf_to_images(src, workdir))
            await send_result(client, chat_id, imgs, "PDF → PNG pages", status)
            return

        if action == "totext":
            out = os.path.join(workdir, f"{base}.txt")
            await run_job(status, lambda: pdf_ops.pdf_to_text(src, out))
            await send_result(client, chat_id, [out], "Extracted text", status)
            return

        await status.edit_text("❓ Unknown action.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
        raise
    finally:
        utils.cleanup(workdir)


async def on_pending_text(client, m):
    uid = m.from_user.id
    job = pending.pop(uid)
    action = job["action"]
    text = (m.text or "").strip()

    if action == "rotate":
        parts = text.split()
        if len(parts) != 2 or parts[1] not in ("90", "180", "270", "-90"):
            pending[uid] = job
            await m.reply_text("Format: <code>1-3,7 90</code> (90/180/270). Try again.")
            return
        spec, degrees = parts[0], int(parts[1])
    elif action == "splitn":
        if not text.isdigit() or int(text) < 1:
            pending[uid] = job
            await m.reply_text("Send a positive number of pages, e.g. <code>10</code>.")
            return
        spec = text
    else:
        spec = text

    status = await m.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        src_msg = await client.get_messages(job["chat_id"], job["msg_id"])
        media = _media_of(src_msg)
        if not media:
            raise ValueError("Source message no longer has a file.")
        name, size = media
        if size and size > config.MAX_FILE_MB * 1024 * 1024:
            raise ValueError(f"File over {config.MAX_FILE_MB} MB limit.")
        src = os.path.join(workdir, utils.safe_name(name))
        await src_msg.download(file_name=src)
        base = utils.stem_of(src)
        outs = []

        if action == "split" or action == "extract":
            out = os.path.join(workdir, f"{base}_{action}.pdf")
            await run_job(status, lambda: pdf_ops.split_ranges(src, spec, out))
            outs = [out]
        elif action == "splitn":
            outs = await run_job(status, lambda: pdf_ops.split_every(src, int(spec), workdir))
        elif action == "delete":
            out = os.path.join(workdir, f"{base}_deleted.pdf")
            await run_job(status, lambda: pdf_ops.delete_pages(src, spec, out))
            outs = [out]
        elif action == "rotate":
            out = os.path.join(workdir, f"{base}_rotated.pdf")
            await run_job(status, lambda: pdf_ops.rotate_pages(src, spec, degrees, out))
            outs = [out]
        elif action == "reorder":
            out = os.path.join(workdir, f"{base}_reordered.pdf")
            await run_job(status, lambda: pdf_ops.reorder_pages(src, spec, out))
            outs = [out]
        elif action == "watermark":
            out = os.path.join(workdir, f"{base}_watermarked.pdf")
            await run_job(status, lambda: pdf_ops.watermark(src, text, out))
            outs = [out]
        elif action == "unlock":
            out = os.path.join(workdir, f"{base}_unlocked.pdf")
            pw = None if text in ("-", "") else text
            await run_job(status, lambda: pdf_ops.unlock(src, out, pw))
            outs = [out]
        else:
            raise ValueError(f"Unknown action {action}")

        await status.edit_text("⬆️ Uploading…")
        await send_result(client, m.chat.id, outs, f"{action} — done", status)
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


async def cmd_cancel(client, m):
    uid = m.from_user.id
    if uid in pending:
        pending.pop(uid)
        await m.reply_text("✅ Cancelled.")
    else:
        await m.reply_text("Nothing pending.")


# --------------------------------------------------------------- basket ----
async def cmd_add(client, m):
    src = m.reply_to_message
    if not src or not _media_of(src):
        await m.reply_text("↩️ Reply to a file with /add to put it in your basket.")
        return
    baskets.setdefault(m.from_user.id, []).append(src)
    n = len(baskets[m.from_user.id])
    await m.reply_text(f"🧺 Basket: {n} file(s). /zip when ready, /clear to empty.")


async def cmd_basket(client, m):
    b = baskets.get(m.from_user.id, [])
    if not b:
        await m.reply_text("🧺 Basket is empty — reply to files with /add.")
        return
    lines = [f"{i+1}. {utils.safe_name(_media_of(s)[0])}" for i, s in enumerate(b)]
    await m.reply_text("🧺 Basket:\n" + "\n".join(lines[:30]))


async def cmd_clear(client, m):
    baskets.pop(m.from_user.id, None)
    await m.reply_text("🧺 Basket emptied.")


async def cmd_zip(client, m):
    uid = m.from_user.id
    b = baskets.get(uid, [])
    if not b:
        await m.reply_text("🧺 Basket is empty — reply to files with /add first.")
        return
    if not rate_ok(uid):
        await m.reply_text("⏳ Rate limit hit — try again in a bit.")
        return
    status = await m.reply_text(f"⏬ Downloading {len(b)} file(s)…")
    workdir = utils.new_workdir()
    try:
        paths = []
        for i, s in enumerate(b):
            media = _media_of(s)
            name, size = media
            if size and size > config.MAX_FILE_MB * 1024 * 1024:
                raise ValueError(f"{name} is over the {config.MAX_FILE_MB} MB limit.")
            p = os.path.join(workdir, f"{i:02d}_{utils.safe_name(name)}")
            await s.download(file_name=p)
            paths.append(p)
        out = os.path.join(workdir, "basket.zip")
        await run_job(status, lambda: archive_ops.create_zip(paths, out))
        await status.edit_text("⬆️ Uploading…")
        await client.send_document(
            m.chat.id, document=out, file_name="basket.zip",
            caption=f"{len(paths)} files zipped ({utils.human_size(os.path.getsize(out))})",
        )
        baskets.pop(uid, None)
        await status.edit_text("✅ Done — basket cleared.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


# -------------------------------------------------------------- archives ----
async def cmd_unzip(client, m):
    src = m.reply_to_message
    if not src or not _media_of(src):
        await m.reply_text("↩️ Reply to a zip/7z/rar/tar file with /unzip.")
        return
    if not rate_ok(m.from_user.id):
        await m.reply_text("⏳ Rate limit hit — try again in a bit.")
        return
    name, size = _media_of(src)
    if size and size > config.MAX_FILE_MB * 1024 * 1024:
        await m.reply_text(f"❌ File over {config.MAX_FILE_MB} MB limit.")
        return
    status = await m.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        path = os.path.join(workdir, utils.safe_name(name))
        await src.download(file_name=path)
        outdir = os.path.join(workdir, "out")
        os.makedirs(outdir, exist_ok=True)
        count = await run_job(status, lambda: archive_ops.extract(path, outdir))
        if count == 0:
            raise ValueError("Nothing was extracted — archive empty or unsupported.")
        files = []
        for root, _dirs, fs in os.walk(outdir):
            files.extend(os.path.join(root, f) for f in fs)
        await status.edit_text(f"⬆️ Uploading {len(files)} file(s)…")
        await send_result(client, m.chat.id, files, f"Extracted {count} files", status)
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


async def cmd_splitfile(client, m):
    src = m.reply_to_message
    if not src or not _media_of(src):
        await m.reply_text("↩️ Reply to a file with /splitfile <MB per part>.")
        return
    args = (m.text or "").split()
    part_mb = int(args[1]) if len(args) > 1 and args[1].isdigit() else 200
    name, size = _media_of(src)
    if size and size > config.MAX_FILE_MB * 1024 * 1024:
        await m.reply_text(f"❌ File over {config.MAX_FILE_MB} MB limit.")
        return
    status = await m.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        path = os.path.join(workdir, utils.safe_name(name))
        await src.download(file_name=path)
        parts = await run_job(
            status, lambda: archive_ops.split_file(path, workdir, part_mb)
        )
        await status.edit_text(f"⬆️ Uploading {len(parts)} part(s)…")
        await send_result(client, m.chat.id, parts, f"Split into {part_mb} MB parts", status)
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


# ------------------------------------------------------------- conversion ----
async def cmd_convert(client, m):
    src = m.reply_to_message
    if not src or not src.document:
        await m.reply_text("↩️ Reply to a document (doc/xlsx/pptx/epub/md/html) with /convert.")
        return
    if not rate_ok(m.from_user.id):
        await m.reply_text("⏳ Rate limit hit — try again in a bit.")
        return
    status = await m.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        path = os.path.join(workdir, utils.safe_name(src.document.file_name))
        await src.download(file_name=path)
        out = await run_job(status, lambda: convert_ops.to_pdf(path, workdir))
        await status.edit_text("⬆️ Uploading…")
        await client.send_document(
            m.chat.id, document=out, file_name=os.path.basename(out),
            caption=f"Converted {utils.safe_name(src.document.file_name)} → PDF",
        )
        await status.edit_text("✅ Done.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


async def cmd_imgc(client, m):
    src = m.reply_to_message
    is_img = (src and (src.photo or (src.document and (src.document.mime_type or "").startswith("image/"))))
    if not is_img:
        await m.reply_text("↩️ Reply to a photo or image file with /imgc [quality 1-95].")
        return
    args = (m.text or "").split()
    quality = int(args[1]) if len(args) > 1 and args[1].isdigit() else 70
    quality = max(1, min(quality, 95))
    status = await m.reply_text("⏬ Downloading…")
    workdir = utils.new_workdir()
    try:
        if src.photo:
            path = os.path.join(workdir, "photo.jpg")
        else:
            path = os.path.join(workdir, utils.safe_name(src.document.file_name))
        await src.download(file_name=path)
        out = os.path.join(workdir, "compressed.jpg")
        before = os.path.getsize(path)
        await run_job(status, lambda: convert_ops.compress_image(path, out, quality))
        after = os.path.getsize(out)
        await status.edit_text("⬆️ Uploading…")
        await client.send_document(
            m.chat.id, document=out, file_name="compressed.jpg",
            caption=f"q={quality}: {utils.human_size(before)} → {utils.human_size(after)}",
        )
        await status.edit_text("✅ Done.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


# ----------------------------------------------------------------- AI ----
async def _ai_run(client, m, label, n_arg_default):
    src = m.reply_to_message
    if not src:
        await m.reply_text(f"↩️ Reply to a PDF or .txt with this command.")
        return
    if not rate_ok(m.from_user.id):
        await m.reply_text("⏳ Rate limit hit — try again in a bit.")
        return
    args = (m.text or "").split()
    n = int(args[1]) if len(args) > 1 and args[1].isdigit() else n_arg_default
    status = await m.reply_text("⏬ Downloading & extracting text…")
    workdir = utils.new_workdir()
    try:
        text = await ai_material_text(src, workdir)
        await status.edit_text(f"🤖 Generating {label}… (free tier speed, may take a minute)")
        return n, status, workdir, text
    except Exception as e:
        await status.edit_text(f"❌ {e}")
        utils.cleanup(workdir)
        return None


async def cmd_cards(client, m):
    r = await _ai_run(client, m, "flashcards", 20)
    if not r:
        return
    n, status, workdir, text = r
    try:
        provider, raw = await asyncio.to_thread(
            ai.chat,
            cards.CARDS_PROMPT.format(n=n, material=text),
            cards.CARDS_SYSTEM,
            True,
        )
        data = ai.parse_json(raw)
        pairs = [(c["front"], c["back"]) for c in data["cards"]]
        if not pairs:
            raise ValueError("Model returned no cards — try again.")
        deck_name = f"StudyTools {time.strftime('%Y-%m-%d')}"
        out = os.path.join(workdir, f"flashcards_{n}.apkg")
        await run_job(status, lambda: cards.build_apkg(pairs, deck_name, out))
        await status.edit_text("⬆️ Uploading deck…")
        await client.send_document(
            m.chat.id, document=out, file_name=os.path.basename(out),
            caption=f"🃏 {len(pairs)} Anki cards (via {provider}). Import into Anki!",
        )
        await status.edit_text("✅ Done.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


async def cmd_summary(client, m):
    r = await _ai_run(client, m, "summary", 0)
    if not r:
        return
    _n, status, workdir, text = r
    try:
        provider, out_text = await asyncio.to_thread(
            ai.chat,
            cards.SUMMARY_PROMPT.format(material=text),
            cards.SUMMARY_SYSTEM,
            False,
        )
        out = os.path.join(workdir, "summary.md")
        with open(out, "w", encoding="utf-8") as f:
            f.write(out_text)
        await status.edit_text("⬆️ Uploading…")
        await client.send_document(
            m.chat.id, document=out, file_name="summary.md",
            caption=f"📝 High-yield summary (via {provider})",
        )
        preview = out_text[:1500] + ("…" if len(out_text) > 1500 else "")
        await status.edit_text(f"✅ Done.\n\n{preview}")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


async def cmd_quiz(client, m):
    r = await _ai_run(client, m, "quiz", 10)
    if not r:
        return
    n, status, workdir, text = r
    try:
        provider, raw = await asyncio.to_thread(
            ai.chat,
            cards.QUIZ_PROMPT.format(n=n, material=text),
            cards.QUIZ_SYSTEM,
            True,
        )
        data = ai.parse_json(raw)
        qs = data["questions"]
        if not qs:
            raise ValueError("Model returned no questions — try again.")
        lines = [f"🩺 PRACTICE QUIZ — {len(qs)} questions\n"]
        key = []
        for i, q in enumerate(qs, 1):
            lines.append(f"Q{i}. {q['q']}")
            for letter, opt in zip("ABCD", q["options"]):
                lines.append(f"   {letter}) {opt}")
            lines.append("")
            key.append(
                f"{i}-{q['answer']} — {q.get('explanation', '').strip()}"
            )
        lines.append("\n=== ANSWER KEY ===\n" + "\n".join(key))
        out = os.path.join(workdir, f"quiz_{len(qs)}q.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        await status.edit_text("⬆️ Uploading…")
        await client.send_document(
            m.chat.id, document=out, file_name=os.path.basename(out),
            caption=f"🩺 {len(qs)} MCQs + answer key (via {provider})",
        )
        await status.edit_text("✅ Done.")
    except Exception as e:
        await status.edit_text(f"❌ {e}")
    finally:
        utils.cleanup(workdir)


# ------------------------------------------------------------- register ----
def register(app):
    M = MessageHandler
    app.add_handler(M(cmd_start, filters.command("start") & AUTH))
    app.add_handler(M(cmd_help, filters.command(["help", "menu"]) & AUTH))
    app.add_handler(M(cmd_provider, filters.command("provider") & AUTH))
    app.add_handler(M(cmd_pdf, filters.command("pdf") & AUTH))
    app.add_handler(M(cmd_add, filters.command("add") & AUTH))
    app.add_handler(M(cmd_basket, filters.command("basket") & AUTH))
    app.add_handler(M(cmd_clear, filters.command("clear") & AUTH))
    app.add_handler(M(cmd_zip, filters.command("zip") & AUTH))
    app.add_handler(M(cmd_unzip, filters.command(["unzip", "extract"]) & AUTH))
    app.add_handler(M(cmd_splitfile, filters.command("splitfile") & AUTH))
    app.add_handler(M(cmd_convert, filters.command("convert") & AUTH))
    app.add_handler(M(cmd_imgc, filters.command(["imgc", "imgcompress"]) & AUTH))
    app.add_handler(M(cmd_cancel, filters.command("cancel") & AUTH))
    app.add_handler(M(cmd_cards, filters.command("cards") & AUTH))
    app.add_handler(M(cmd_summary, filters.command("summary") & AUTH))
    app.add_handler(M(cmd_quiz, filters.command("quiz") & AUTH))
    app.add_handler(CallbackQueryHandler(on_pdf_callback, filters.regex(r"^pdf:")))
    app.add_handler(M(on_pending_text, PENDING))
