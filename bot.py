import os

try:
    from pyrogram import Client
except ImportError:  # pyrofork/kurigram keep the same import path
    raise SystemExit("Install deps first: pip install -r requirements.txt")

import config
import handlers

# Session file must live in a writable dir regardless of the working directory
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)

app = Client(
    os.path.join(DATA_DIR, "studytools"),
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    bot_token=config.BOT_TOKEN,
    workers=8,
    sleep_threshold=30,
)

handlers.register(app)

if __name__ == "__main__":
    if not (config.BOT_TOKEN and config.API_ID and config.API_HASH):
        raise SystemExit("Missing BOT_TOKEN / API_ID / API_HASH — check your .env")
    print("StudyToolsBot starting…")
    app.run()
