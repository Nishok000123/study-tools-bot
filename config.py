"""Central configuration — reads from .env"""
import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
API_ID = int(os.getenv("API_ID") or 0)
API_HASH = os.getenv("API_HASH", "")

# Optional: comma/space separated user IDs allowed to use the bot.
# Empty = open to everyone.
ALLOWED_USER_IDS = {
    int(x)
    for x in os.getenv("ALLOWED_USER_IDS", "").replace(",", " ").split()
    if x.strip().isdigit()
}

# Hard cap for any processed file (Telegram bot limit is ~2GB)
MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "1900"))

# ---- Free AI providers (set any/all; fallback order: gemini -> groq -> openrouter) ----
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.getenv(
    "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
)

# AI generation caps
MAX_TEXT_CHARS = int(os.getenv("MAX_TEXT_CHARS", "60000"))  # text sent to the AI
