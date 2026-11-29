from .config import env
from .groq_service import client

STT_MODELS = [m for m in [env("GROQ_STT_MODEL"), "whisper-large-v3-turbo", "whisper-large-v3"] if m]

WHISPER_LANG = {"pt-AO": "pt", "pt-BR": "pt", "en": "en", "fr": "fr", "es": "es"}


def transcribe(data: bytes, filename: str, language: str | None = None) -> str:
    """Transcreve áudio com Whisper (Groq). A língua escolhida serve de pista para o modelo."""
    code = WHISPER_LANG.get(language or "")
    last: Exception | None = None
    for model in STT_MODELS:
        try:
            kwargs = {"language": code} if code else {}
            res = client.audio.transcriptions.create(
                file=(filename, data),
                model=model,
                response_format="json",
                temperature=0.0,
                **kwargs,
            )
            return (getattr(res, "text", None) or "").strip()
        except Exception as e:
            print(f"stt error ({model}):", repr(e)[:400])
            last = e
    raise last or RuntimeError("sem modelo de transcrição")
