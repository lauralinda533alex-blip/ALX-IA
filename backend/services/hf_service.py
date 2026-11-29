import re

import httpx
from groq import Groq

from .config import GROQ_API_KEY, HF_TOKEN, env

_groq = Groq(api_key=GROQ_API_KEY)

# 1) Groq (grátis com a mesma chave); 2) Hugging Face (precisa de créditos) como reserva.
GROQ_VISION_MODELS = [m for m in [env("GROQ_VISION_MODEL"), "qwen/qwen3.8-27b", "qwen/qwen3.6-27b"] if m]
HF_MODELS = [m for m in [env("HF_VISION_MODEL"), "Qwen/Qwen3.8-27B"] if m]

PROMPT = """Analisa esta imagem com cuidado e de forma objectiva.
- Descreve o que vês (pessoas, objectos, cenário, cores, contexto). Se forem personagens de anime, jogos ou desenhos, identifica-os se os reconheceres.
- Transcreve fielmente TODO o texto visível (OCR), mantendo a estrutura (tabelas, listas, campos).
- Se for um print/ecrã, documento, recibo, roupa ou comida, destaca os detalhes relevantes (valores, datas, nomes, marcas, ingredientes).
- Se o utilizador fez uma pergunta, responde-lhe com base na imagem.
Nunca inventes o que não está visível; se algo estiver ilegível, diz.
Pergunta do utilizador: {question}"""

_THINK = re.compile(r"<think>.*?</think>", re.S)


def _messages(data_url: str, question: str) -> list[dict]:
    return [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT.format(question=question)},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }
    ]


def _clean(text: str | None) -> str:
    return _THINK.sub("", text or "").strip()


def describe_image(data_url: str, question: str) -> str:
    last: Exception | None = None

    for model in GROQ_VISION_MODELS:
        try:
            res = _groq.chat.completions.create(
                model=model,
                messages=_messages(data_url, question),
                temperature=0.2,
                max_tokens=4000,
            )
            text = _clean(res.choices[0].message.content)
            if text:
                print(f"vision ok (groq {model})")
                return text
        except Exception as e:
            print(f"vision error (groq {model}):", repr(e)[:400])
            last = e

    if HF_TOKEN:
        for model in HF_MODELS:
            try:
                res = httpx.post(
                    "https://router.huggingface.co/v1/chat/completions",
                    headers={"Authorization": f"Bearer {HF_TOKEN}"},
                    json={"model": model, "max_tokens": 2000, "temperature": 0.2, "messages": _messages(data_url, question)},
                    timeout=120,
                )
                if res.status_code >= 400:
                    print(f"vision http {res.status_code} (hf {model}): {res.text[:300]}")
                    last = RuntimeError(f"HF HTTP {res.status_code}")
                    continue
                text = _clean(res.json()["choices"][0]["message"]["content"])
                if text:
                    print(f"vision ok (hf {model})")
                    return text
            except Exception as e:
                print(f"vision error (hf {model}):", repr(e)[:400])
                last = e

    raise last or RuntimeError("sem resposta do modelo de visão")
