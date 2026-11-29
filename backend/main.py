import datetime as dt
import json

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from services import groq_service as llm
from services import memory as mem
from services.config import ALLOWED_EMAILS, FRONTEND_URL, LANG_NAMES, TAVILY_API_KEY
from services.prompts import SEARCH_DECISION_PROMPT, build_system_prompt
from services.supabase_client import db, get_user
from services.tavily_service import tavily_search

app = FastAPI(title="ALX-IA API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL.rstrip("/"), "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- auth ----------
def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sem autenticação")
    token = authorization.split(" ", 1)[1]
    try:
        user = get_user(token)
    except Exception:
        raise HTTPException(401, "Token inválido")
    if not user:
        raise HTTPException(401, "Token inválido")
    if ALLOWED_EMAILS and (user.email or "").lower() not in ALLOWED_EMAILS:
        raise HTTPException(403, "Utilizador não autorizado")
    return user


def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


# ---------- schemas ----------
class ChatIn(BaseModel):
    conversation_id: str | None = None
    message: str
    language: str | None = None


class TitleIn(BaseModel):
    title: str


class MemoryIn(BaseModel):
    content: str
    kind: str = "fact"


class ProfileIn(BaseModel):
    language: str | None = None
    display_name: str | None = None
    persona: str | None = None


# ---------- health ----------
@app.get("/health")
def health():
    return {"ok": True}


# ---------- profile ----------
@app.get("/api/profile")
def get_profile(user=Depends(current_user)):
    rows = db.table("profiles").select("*").eq("id", user.id).limit(1).execute().data
    if not rows:
        rows = db.table("profiles").insert({"id": user.id}).execute().data
    return rows[0]


@app.patch("/api/profile")
def update_profile(body: ProfileIn, user=Depends(current_user)):
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    if "language" in patch and patch["language"] not in LANG_NAMES:
        raise HTTPException(400, "Língua inválida")
    if not patch:
        return get_profile(user)
    db.table("profiles").upsert({"id": user.id, **patch}).execute()
    return get_profile(user)


# ---------- conversations ----------
def owned_conversation(cid: str, uid: str):
    rows = db.table("conversations").select("id").eq("id", cid).eq("user_id", uid).limit(1).execute().data
    if not rows:
        raise HTTPException(404, "Conversa não encontrada")


@app.get("/api/conversations")
def list_conversations(user=Depends(current_user)):
    return (
        db.table("conversations")
        .select("id,title,updated_at")
        .eq("user_id", user.id)
        .order("updated_at", desc=True)
        .limit(200)
        .execute()
        .data
    )


@app.post("/api/conversations")
def create_conversation(body: TitleIn | None = None, user=Depends(current_user)):
    title = (body.title if body else "") or "Nova conversa"
    return db.table("conversations").insert({"user_id": user.id, "title": title[:80]}).execute().data[0]


@app.patch("/api/conversations/{cid}")
def rename_conversation(cid: str, body: TitleIn, user=Depends(current_user)):
    owned_conversation(cid, user.id)
    title = body.title.strip()[:80] or "Sem título"
    return db.table("conversations").update({"title": title}).eq("id", cid).eq("user_id", user.id).execute().data[0]


@app.delete("/api/conversations/{cid}", status_code=204)
def delete_conversation(cid: str, user=Depends(current_user)):
    owned_conversation(cid, user.id)
    db.table("conversations").delete().eq("id", cid).eq("user_id", user.id).execute()


@app.get("/api/conversations/{cid}/messages")
def list_messages(cid: str, user=Depends(current_user)):
    owned_conversation(cid, user.id)
    return (
        db.table("messages")
        .select("id,role,content,sources,created_at")
        .eq("conversation_id", cid)
        .eq("user_id", user.id)
        .order("created_at")
        .execute()
        .data
    )


# ---------- memories ----------
@app.get("/api/memories")
def list_memories(user=Depends(current_user)):
    return (
        db.table("memories")
        .select("id,kind,content,created_at")
        .eq("user_id", user.id)
        .order("created_at", desc=True)
        .execute()
        .data
    )


@app.post("/api/memories")
def create_memory(body: MemoryIn, user=Depends(current_user)):
    kind = body.kind if body.kind in mem.KINDS else "fact"
    content = body.content.strip()
    if not content:
        raise HTTPException(400, "Conteúdo vazio")
    return db.table("memories").insert({"user_id": user.id, "kind": kind, "content": content[:500]}).execute().data[0]


@app.patch("/api/memories/{mid}")
def update_memory(mid: str, body: MemoryIn, user=Depends(current_user)):
    kind = body.kind if body.kind in mem.KINDS else "fact"
    rows = (
        db.table("memories")
        .update({"content": body.content.strip()[:500], "kind": kind})
        .eq("id", mid)
        .eq("user_id", user.id)
        .execute()
        .data
    )
    if not rows:
        raise HTTPException(404, "Memória não encontrada")
    return rows[0]


@app.delete("/api/memories/{mid}", status_code=204)
def delete_memory(mid: str, user=Depends(current_user)):
    db.table("memories").delete().eq("id", mid).eq("user_id", user.id).execute()


# ---------- chat (streaming SSE) ----------
@app.post("/api/chat")
def chat(body: ChatIn, user=Depends(current_user)):
    uid = user.id
    text = body.message.strip()
    if not text:
        raise HTTPException(400, "Mensagem vazia")

    prof = (db.table("profiles").select("language,display_name,persona").eq("id", uid).limit(1).execute().data or [{}])[0]
    lang = body.language if body.language in LANG_NAMES else (prof.get("language") or "pt-AO")

    cid = body.conversation_id
    if cid:
        owned_conversation(cid, uid)
    else:
        cid = db.table("conversations").insert({"user_id": uid, "title": text[:60]}).execute().data[0]["id"]

    hist_rows = (
        db.table("messages")
        .select("role,content")
        .eq("conversation_id", cid)
        .eq("user_id", uid)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
        .data
        or []
    )
    hist = [{"role": r["role"], "content": r["content"]} for r in reversed(hist_rows) if r["role"] in ("user", "assistant")]
    memories = mem.load(uid)

    db.table("messages").insert(
        {"conversation_id": cid, "user_id": uid, "role": "user", "content": text, "language": lang}
    ).execute()

    today = dt.datetime.now(dt.timezone.utc).strftime("%A, %d/%m/%Y")

    def gen():
        yield sse({"type": "start", "conversation_id": cid})

        sources: list[dict] = []
        if TAVILY_API_KEY:
            try:
                decision = llm.complete_json(
                    SEARCH_DECISION_PROMPT.format(today=today),
                    json.dumps({"recent": hist[-4:], "message": text}, ensure_ascii=False),
                )
                if decision.get("search") and decision.get("query"):
                    yield sse({"type": "status", "text": "A pesquisar na web…"})
                    sources = tavily_search(str(decision["query"]))
                    if sources:
                        yield sse({"type": "sources", "sources": [{"title": s["title"], "url": s["url"]} for s in sources]})
            except Exception as e:  # pesquisa é opcional: nunca bloqueia a resposta
                print("search error:", repr(e))
                sources = []

        system = build_system_prompt(
            name=prof.get("display_name"),
            persona=prof.get("persona"),
            lang=lang,
            memories=memories,
            sources=sources,
            today=today,
        )
        messages = [{"role": "system", "content": system}] + hist + [{"role": "user", "content": text}]

        parts: list[str] = []
        try:
            for piece in llm.stream_chat(messages):
                parts.append(piece)
                yield sse({"type": "delta", "text": piece})
        except Exception as e:
            print("llm error:", repr(e))
            yield sse({"type": "error", "text": "Não consegui gerar a resposta. Tenta novamente."})
            if not parts:
                return

        answer = "".join(parts)
        try:
            db.table("messages").insert(
                {
                    "conversation_id": cid,
                    "user_id": uid,
                    "role": "assistant",
                    "content": answer,
                    "language": lang,
                    "sources": [{"title": s["title"], "url": s["url"]} for s in sources] or None,
                }
            ).execute()
            db.table("conversations").update({"updated_at": now_iso()}).eq("id", cid).execute()
        except Exception as e:
            print("save error:", repr(e))

        yield sse({"type": "done", "conversation_id": cid})

        try:
            mem.extract_and_save(uid, cid, text, memories)
        except Exception as e:
            print("memory error:", repr(e))

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
