import json
import re

from groq import Groq

from .config import FALLBACK_MODEL, FAST_MODEL, GROQ_API_KEY, MAIN_MODEL

client = Groq(api_key=GROQ_API_KEY)
GROQ_READY = bool(GROQ_API_KEY)


def _extra(model: str, effort: str) -> dict:
    # Modelos gpt-oss são de raciocínio: controla o esforço para equilibrar qualidade e velocidade.
    return {"reasoning_effort": effort} if model.startswith("openai/gpt-oss") else {}


def stream_chat(messages: list[dict]):
    """Gera a resposta em streaming. Se o modelo principal falhar antes de produzir texto, usa o de reserva."""
    last: Exception | None = None
    for model in [MAIN_MODEL, FALLBACK_MODEL]:
        started = False
        try:
            stream = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.7,
                max_tokens=8192,
                stream=True,
                **_extra(model, "medium"),
            )
            for chunk in stream:
                if not chunk.choices:
                    continue
                piece = chunk.choices[0].delta.content
                if piece:
                    started = True
                    yield piece
            return
        except Exception as e:
            print(f"groq stream error ({model}):", repr(e))
            last = e
            if started:
                raise
    raise last or RuntimeError("sem modelo disponível")


def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text or "", re.S)
        return json.loads(m.group(0)) if m else {}


def complete_json(system: str, user: str, model: str | None = None) -> dict:
    """Chamada rápida que devolve JSON (router de acções, extração de memórias)."""
    models = [model] if model else [FAST_MODEL, FALLBACK_MODEL]
    msgs = [
        {"role": "system", "content": system + "\nResponde apenas com JSON válido."},
        {"role": "user", "content": user},
    ]
    last: Exception | None = None
    for m in models:
        for use_json_mode in (True, False):
            try:
                kwargs = {"response_format": {"type": "json_object"}} if use_json_mode else {}
                res = client.chat.completions.create(
                    model=m,
                    messages=msgs,
                    temperature=0,
                    max_tokens=1024,
                    **_extra(m, "low"),
                    **kwargs,
                )
                return _parse_json(res.choices[0].message.content or "{}")
            except Exception as e:
                print(f"groq json error ({m}, json_mode={use_json_mode}):", repr(e)[:300])
                last = e
    raise last or RuntimeError("sem modelo disponível")
