import json

from groq import Groq

from .config import FAST_MODEL, GROQ_API_KEY, MAIN_MODEL

client = Groq(api_key=GROQ_API_KEY)


def stream_chat(messages: list[dict]):
    """Gera a resposta em streaming (yield de pedaços de texto)."""
    stream = client.chat.completions.create(
        model=MAIN_MODEL,
        messages=messages,
        temperature=0.7,
        max_tokens=4096,
        stream=True,
    )
    for chunk in stream:
        if not chunk.choices:
            continue
        piece = chunk.choices[0].delta.content
        if piece:
            yield piece


def complete_json(system: str, user: str, model: str = FAST_MODEL) -> dict:
    """Chamada rápida que devolve JSON (decisões de tools, extração de memórias)."""
    res = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    return json.loads(res.choices[0].message.content or "{}")
