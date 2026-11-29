import json

from .groq_service import complete_json
from .supabase_client import db

KINDS = {"preference", "fact", "date", "person", "other"}

EXTRACT_PROMPT = """Extrai memórias de longo prazo a partir da mensagem do utilizador.
Devolve APENAS JSON: {"memories": [{"kind": "preference|fact|date|person|other", "content": "..."}]}

Regras:
- Guarda só informação duradoura que o utilizador afirmou sobre si (preferências, factos, datas, pessoas, projectos).
- Ignora perguntas, pedidos pontuais, conversa casual e o que já está em "known".
- Cada memória é uma frase curta e clara, na língua do utilizador, ex.: "O utilizador prefere respostas curtas."
- Nunca guardes passwords, chaves de API, tokens, números de cartão ou de documentos.
- Se não houver nada a guardar, devolve {"memories": []}. Máximo 3 memórias."""


def load(user_id: str, limit: int = 60) -> list[dict]:
    return (
        db.table("memories")
        .select("id,kind,content")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )


def extract_and_save(user_id: str, conversation_id: str, user_msg: str, existing: list[dict]) -> int:
    known = [m["content"] for m in existing]
    data = complete_json(EXTRACT_PROMPT, json.dumps({"known": known, "message": user_msg}, ensure_ascii=False))
    known_lower = {k.lower() for k in known}
    rows = []
    for m in (data.get("memories") or [])[:3]:
        content = (m.get("content") or "").strip()
        if not content or content.lower() in known_lower:
            continue
        kind = m.get("kind") if m.get("kind") in KINDS else "fact"
        rows.append(
            {
                "user_id": user_id,
                "kind": kind,
                "content": content[:500],
                "source_conversation_id": conversation_id,
            }
        )
    if rows:
        db.table("memories").insert(rows).execute()
    return len(rows)
