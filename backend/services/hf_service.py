import re

import httpx

from .config import HF_TOKEN, env

# Tenta o modelo definido em HF_VISION_MODEL e depois alternativas (a disponibilidade varia por provider).
MODELS = [
    m
    for m in [
        env("HF_VISION_MODEL"),
        "Qwen/Qwen3.8-27B",
        "Qwen/Qwen3.8-27B:featherless-ai",
        "Qwen/Qwen3.8-Flash-Next",
        "Qwen/Qwen2.5-VL-32B-Instruct",
    ]
    if m
]

PROMPT = """Analisa esta imagem com cuidado e de forma objectiva.
- Descreve o que vês (pessoas, objectos, cenário, cores, contexto). Se forem personagens de anime, jogos ou desenhos, identifica-os se os reconheceres.
- Transcreve fielmente TODO o texto visível (OCR), mantendo a estrutura (tabelas, listas, campos).
- Se for um print/ecrã, documento, recibo, roupa ou comida, destaca os detalhes relevantes (valores, datas, nomes, marcas, ingredientes).
- Se o utilizador fez uma pergunta, responde-lhe com base na imagem.
Nunca inventes o que não está visível; se algo estiver ilegível, diz.
Pergunta do utilizador: {question}"""

_THINK = re.compile(r"<think>.*?</think>", re.S)


def describe_image(data_url: str, question: str) -> str:
    last: Exception | None = None
    for model in MODELS:
        try:
            res = httpx.post(
                "https://router.huggingface.co/v1/chat/completions",
                headers={"Authorization": f"Bearer {HF_TOKEN}"},
                json={
                    "model": model,
                    "max_tokens": 2000,
                    "temperature": 0.2,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": PROMPT.format(question=question)},
                                {"type": "image_url", "image_url": {"url": data_url}},
                            ],
                        }
                    ],
                },
                timeout=120,
            )
            if res.status_code >= 400:
                print(f"vision http {res.status_code} ({model}): {res.text[:400]}")
                last = RuntimeError(f"HTTP {res.status_code}")
                continue
            text = (res.json()["choices"][0]["message"]["content"] or "")
            text = _THINK.sub("", text).strip()
            if text:
                print(f"vision ok ({model})")
                return text
        except Exception as e:
            print(f"vision error ({model}):", repr(e))
            last = e
    raise last or RuntimeError("sem resposta do modelo de visão")
