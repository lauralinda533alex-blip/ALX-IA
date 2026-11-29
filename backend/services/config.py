import os

from dotenv import load_dotenv

load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


SUPABASE_URL = env("SUPABASE_URL")
SUPABASE_SERVICE_KEY = env("SUPABASE_SERVICE_KEY")
GROQ_API_KEY = env("GROQ_API_KEY")
TAVILY_API_KEY = env("TAVILY_API_KEY")
HF_TOKEN = env("HF_TOKEN")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:5173")
ALLOWED_EMAILS = [e.strip().lower() for e in env("ALLOWED_EMAILS").split(",") if e.strip()]

# O Groq desactivou llama-3.3-70b-versatile e llama-3.1-8b-instant (16/08/2026).
MAIN_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")
FAST_MODEL = env("GROQ_FAST_MODEL", "openai/gpt-oss-20b")
FALLBACK_MODEL = env("GROQ_FALLBACK_MODEL", "qwen/qwen3.6-27b")

LANG_NAMES = {
    "pt-AO": "português de Angola",
    "pt-BR": "português do Brasil",
    "en": "English",
    "fr": "français",
    "es": "español",
}
