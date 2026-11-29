# StudyToolsBot 📚

One Telegram bot for all your study file work — PDF tools, archives, document
conversion, image compression, and AI flashcards / summaries / quizzes
(multi-provider free AI with automatic fallback).

Built on **Pyrogram (Pyrofork)** — MTProto directly, so files up to ~2 GB work
without needing a self-hosted Bot API server.

## Features

| Area | Commands |
|------|----------|
| PDF (reply to a PDF) | `/pdf` menu → compress (low/med/high), split by ranges, split every N, extract, delete, rotate, reorder pages, → PNG, → text, **unlock permission-restricted PDFs**, watermark |
| Archives | `/unzip` (zip/7z/rar/tar), `/add` + `/zip` (pack files), `/splitfile <MB>` |
| Conversion | `/convert` (doc/xlsx/pptx/epub/md/html → PDF), `/imgc [quality]` |
| AI study tools | `/cards [n]` → Anki `.apkg`, `/summary`, `/quiz [n]` + answer key, `/provider` |

Page specs use `1-5,8,11-13` syntax.

## What it will NOT do

- No cracking of PDF open-passwords (permission-restriction removal only, for
  files you have legitimate access to).
- No downloading media from chats where the owner disabled saving/forwarding.

## Setup on your VPS (Ubuntu/Debian, 4 GB RAM)

```bash
# 1. Install Docker
curl -fsSL https://get.docker.com | sh

# 2. Get bot credentials
#    - Token: talk to @BotFather -> /newbot
#    - API_ID / API_HASH: https://my.telegram.org -> API development tools
#    - Your user ID: @userinfobot
#    - AI key (any ONE is enough, more = better fallback):
#      Gemini  https://aistudio.google.com
#      Groq    https://console.groq.com
#      OpenRouter https://openrouter.ai

# 3. Clone / upload this folder, then:
cd study-tools-bot
cp .env.example .env
nano .env          # fill in BOT_TOKEN, API_ID, API_HASH, at least one AI key

# 4. Build and run
docker compose up -d --build
docker compose logs -f bot     # watch the startup
```

The bot appears online in Telegram as soon as logs show the startup banner.

## BotFather command list (paste with /setcommands)

```
start - Show the help menu
pdf - Open the PDF tool menu (reply to a PDF)
add - Add replied file to the zip basket
zip - Pack your basket into a zip
basket - Show basket contents
clear - Empty the basket
unzip - Extract a replied archive (zip/7z/rar/tar)
splitfile - Split a replied file into N MB parts
convert - Convert replied document to PDF
imgc - Compress replied image
cards - AI Anki flashcards from replied PDF/txt
summary - AI high-yield summary of replied PDF/txt
quiz - AI MCQ practice test from replied PDF/txt
cancel - Cancel a pending input
```

## Locking it to just you

Set `ALLOWED_USER_IDS=yourid` in `.env` — everyone else gets "not authorized".

## Memory / disk notes

- All processing happens in container temp dirs and is deleted right after
  each job — nothing is stored.
- The session file lives in `./data/` on the host, so restarts don't need a
  new login.
- 4 GB RAM is comfortable: Ghostscript compression and LibreOffice conversion
  are the heaviest jobs.

## Troubleshooting

- **Bot starts then exits with FloodWait** — normal on first login; it
  retries automatically.
- **LibreOffice conversion returns nothing** — the container needs fonts for
  some docs; they're included (dejavu). Re-send the original file, not a
  Google-Docs-exported link.
- **7z/rar extraction fails** — `unrar-free` handles most rar archives; a few
  rar5 archives with compression need the non-free `unrar` binary instead.
- **AI says all providers failed** — check that at least one API key is set and
  valid (`/provider` shows which are configured).
