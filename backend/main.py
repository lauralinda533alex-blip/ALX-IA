import base64
import datetime as dt
import io
import json
import re
import threading
import uuid

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from pypdf import PdfReader

from routers import jobs, productivity, voice
from services import actions, agent, agent_jobs
from services import groq_service as llm
from services import hf_service
from services import memory as mem
from services.auth import current_user
from services.config import FRONTEND_URL, HF_TOKEN, LANG_NAMES, TAVILY_API_KEY
from services.prompts import build_system_prompt
from services.supabase_client import db
from services.tavily_service import tavily_search

app = FastAPI(title="ALX-IA API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL.rstrip("/"), "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(productivity.router)
app.include_router(voice.router)
app.include_router(jobs.router)


@app.on_event("startup")
def _resume_background_jobs():
    # retoma trabalhos que ficaram a meio (reinício, deploy, servidor que adormeceu)
    threading.Thread(target=agent_jobs.resume_all, daemon=True).start()


BUCKET = "uploads"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
DOC_CHARS = 12000  # texto do PDF enviado ao modelo no pedido actual
DOC_CHARS_HISTORY = 6000  # nas mensagens seguintes da mesma conversa
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}

NO_ENV_NOTE = (
    "O utilizador pediu algo que exige o ambiente de execução (Blender, Godot, scripts…), mas ele NÃO está configurado no servidor (falta o GITHUB_TOKEN). "
    "Diz isso com honestidade e em poucas palavras. Podes, em alternativa, dar o código e os passos para ele correr por conta própria."
)
STARTED_NOTE = (
    "Acabaste de iniciar, EM SEGUNDO PLANO, um trabalho no ambiente de execução para o pedido do utilizador (escrever o código, executar no Blender/Godot/etc. e corrigir erros se for preciso). "
    "Demora normalmente 2 a 6 minutos. Responde em 2 a 3 frases curtas: diz o que vais fazer, que ele pode fechar a app e que o resultado (os ficheiros) aparece nesta mesma conversa quando acabar. "
    "NÃO inventes resultados e NÃO digas que já terminou."
)


def busy_note(active: list[dict]) -> str:
    j = active[0]
    return (
        f"Já existe um trabalho em curso no ambiente de execução («{j.get('title') or 'a preparar'}»: {j.get('status_text') or 'a trabalhar'}). "
        "Diz ao utilizador, em 1 ou 2 frases, que espere esse terminar (o resultado aparece na conversa onde o pediu) antes de pedir outro."
    )


def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


# ---------- anexos ----------
def parse_image(data_url: str) -> tuple[str, bytes]:
    m = re.match(r"^data:(image/(?:jpeg|png|webp));base64,(.+)$", data_url, re.S)
    if not m:
        raise HTTPException(400, "Imagem inválida (usa JPG, PNG ou WEBP)")
    try:
        raw = base64.b64decode(m.group(2), validate=False)
    except Exception:
        raise HTTPException(400, "Imagem inválida")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Imagem demasiado grande (máx. 8 MB)")
    return m.group(1), raw


def parse_pdf(data_url: str) -> bytes:
    m = re.match(r"^data:application/pdf;base64,(.+)$", data_url, re.S)
    if not m:
        raise HTTPException(400, "PDF inválido")
    try:
        raw = base64.b64decode(m.group(1), validate=False)
    except Exception:
        raise HTTPException(400, "PDF inválido")
    if len(raw) > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF demasiado grande (máx. 10 MB)")
    return raw


def pdf_text(raw: bytes, limit: int) -> str:
    try:
        reader = PdfReader(io.BytesIO(raw))
        out, total = [], 0
        for page in reader.pages[:80]:
            t = (page.extract_text() or "").strip()
            if t:
                out.append(t)
                total += len(t)
            if total >= limit:
                break
        return "\n\n".join(out)[:limit]
    except Exception as e:
        print("pdf error:", repr(e)[:300])
        return ""


def store_upload(uid: str, cid: str, kind: str, data: bytes, mime: str, ext: str) -> str | None:
    path = f"{uid}/{uuid.uuid4().hex}.{ext}"
    try:
        db.storage.from_(BUCKET).upload(path, data, {"content-type": mime})
        db.table("uploads").insert(
            {
                "user_id": uid,
                "conversation_id": cid,
                "kind": kind,
                "storage_path": path,
                "mime_type": mime,
                "size_bytes": len(data),
            }
        ).execute()
        return path
    except Exception as e:
        print("upload error:", repr(e)[:300])
        return None


def signed_url(path: str) -> str | None:
    try:
        res = db.storage.from_(BUCKET).create_signed_url(path, 3600)
        return res.get("signedURL") or res.get("signedUrl")
    except Exception as e:
        print("signed url error:", repr(e))
        return None


def with_context(text: str, attachments: list[dict] | None, doc_limit: int) -> str:
    """Junta à mensagem a análise da imagem e/ou o texto do documento anexado."""
    out = text
    for a in attachments or []:
        if a.get("kind") == "image" and a.get("analysis"):
            out += f"\n\n[Imagem anexada — análise automática (usa como se tivesses visto a imagem):\n{a['analysis']}\n]"
        elif a.get("kind") == "pdf" and a.get("text"):
            out += f"\n\n[Documento anexado «{a.get('name', 'documento.pdf')}» — texto extraído:\n{a['text'][:doc_limit]}\n]"
    return out


# ---------- schemas ----------
class ChatIn(BaseModel):
    conversation_id: str | None = None
    message: str = ""
    language: str | None = None
    tz: str | None = None
    image: str | None = None  # data URL (jpeg/png/webp)
    pdf: str | None = None  # data URL (application/pdf)
    pdf_name: str | None = None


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
    rows = (
        db.table("messages")
        .select("id,role,content,sources,attachments,created_at")
        .eq("conversation_id", cid)
        .eq("user_id", user.id)
        .order("created_at")
        .execute()
        .data
    )
    for r in rows:
        atts = r.pop("attachments", None) or []
        img = next((a for a in atts if a.get("kind") == "image" and a.get("path")), None)
        if img:
            r["image_url"] = signed_url(img["path"])
        pdf = next((a for a in atts if a.get("kind") == "pdf"), None)
        if pdf:
            r["file_name"] = pdf.get("name") or "documento.pdf"
        job = next((a for a in atts if a.get("kind") == "job"), None)
        if job:
            r["job"] = {k: v for k, v in job.items() if k != "kind"}
    return rows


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
    image_mime = image_bytes = pdf_bytes = None
    if body.image:
        image_mime, image_bytes = parse_image(body.image)
        text = text or "Descreve esta imagem e lê qualquer texto que apareça nela."
    if body.pdf:
        pdf_bytes = parse_pdf(body.pdf)
        text = text or "Resume este documento de forma clara e destaca os pontos principais."
    if not text:
        raise HTTPException(400, "Mensagem vazia")

    prof = (db.table("profiles").select("language,display_name,persona").eq("id", uid).limit(1).execute().data or [{}])[0]
    lang = body.language if body.language in LANG_NAMES else (prof.get("language") or "pt-AO")
    tz, tz_name = actions.get_tz(body.tz)

    cid = body.conversation_id
    if cid:
        owned_conversation(cid, uid)
    else:
        cid = db.table("conversations").insert({"user_id": uid, "title": text[:60]}).execute().data[0]["id"]

    hist_rows = (
        db.table("messages")
        .select("role,content,attachments")
        .eq("conversation_id", cid)
        .eq("user_id", uid)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
        .data
        or []
    )
    hist = []
    prev_job_id = None
    for r in reversed(hist_rows):
        if r["role"] not in ("user", "assistant"):
            continue
        content = r["content"]
        if r["role"] == "user":
            content = with_context(content, r.get("attachments"), DOC_CHARS_HISTORY)
        else:
            j = next((a for a in (r.get("attachments") or []) if a.get("kind") == "job"), None)
            if j and j.get("id"):
                prev_job_id = j["id"]  # o mais recente fica no fim
        hist.append({"role": r["role"], "content": content})

    memories = mem.load(uid)
    now_local = dt.datetime.now(tz)
    today = now_local.strftime("%A, %d/%m/%Y %H:%M") + f" (fuso {tz_name})"

    def gen():
        yield sse({"type": "start", "conversation_id": cid})

        attachments: list[dict] = []

        # --- imagem (visão) ---
        if image_bytes:
            yield sse({"type": "status", "text": "A analisar a imagem…"})
            path = store_upload(uid, cid, "image", image_bytes, image_mime, EXT[image_mime])
            try:
                if not HF_TOKEN and not llm.GROQ_READY:
                    raise RuntimeError("sem modelo de visão configurado")
                analysis = hf_service.describe_image(body.image, text)
            except Exception as e:
                print("vision failed:", repr(e)[:300])
                analysis = "(não foi possível analisar a imagem; diz ao utilizador que a análise falhou e pede para tentar de novo)"
            attachments.append({"kind": "image", "path": path, "analysis": analysis})

        # --- PDF ---
        if pdf_bytes:
            yield sse({"type": "status", "text": "A ler o documento…"})
            path = store_upload(uid, cid, "pdf", pdf_bytes, "application/pdf", "pdf")
            doc = pdf_text(pdf_bytes, DOC_CHARS)
            if not doc:
                doc = "(não foi possível extrair texto deste PDF; pode ser um scan/imagem ou estar protegido. Diz isso ao utilizador.)"
            attachments.append(
                {"kind": "pdf", "path": path, "name": (body.pdf_name or "documento.pdf")[:120], "text": doc}
            )

        db.table("messages").insert(
            {
                "conversation_id": cid,
                "user_id": uid,
                "role": "user",
                "content": text,
                "language": lang,
                "attachments": attachments or None,
            }
        ).execute()

        # --- router: pesquisa web + acções (lembretes, tarefas, compras) ---
        sources: list[dict] = []
        done_actions: list[dict] = []
        try:
            has_file = bool(image_bytes or pdf_bytes)
            decision = actions.route(text, hist[-4:], tz, tz_name, allow_search=bool(TAVILY_API_KEY) and not has_file)
            done_actions = actions.run_actions(uid, decision["actions"], tz)
            if done_actions:
                yield sse({"type": "actions", "actions": done_actions})
            if decision["search"] and decision["query"]:
                yield sse({"type": "status", "text": "A pesquisar na web…"})
                sources = tavily_search(decision["query"])
                if sources:
                    yield sse({"type": "sources", "sources": [{"title": s["title"], "url": s["url"]} for s in sources]})
        except Exception as e:  # router/pesquisa são opcionais: nunca bloqueiam a resposta
            print("router error:", repr(e)[:300])
            sources = []

        # --- ambiente de execução: arranca em SEGUNDO PLANO (Blender, Godot, scripts...) ---
        job_note = None
        try:
            wants_build = (not done_actions) and agent.wants_build(text, hist[-4:], bool(prev_job_id))
        except Exception as e:
            print("build detect error:", repr(e)[:300])
            wants_build = False
        if wants_build:
            try:
                if not agent.enabled():
                    job_note = NO_ENV_NOTE
                else:
                    active = agent_jobs.active_for_user(uid)
                    if active:
                        job_note = busy_note(active)
                    else:
                        row = agent_jobs.create(uid, cid, text, lang, tz_name, prev_job_id)
                        agent_jobs.kick(row["id"])
                        yield sse({"type": "job_started", "job_id": row["id"]})
                        job_note = STARTED_NOTE
            except Exception as e:
                print("job start error:", repr(e)[:300])
                job_note = "Não consegui iniciar o trabalho em segundo plano por um erro interno. Diz isso com honestidade e sugere tentar de novo."

        try:
            agenda = actions.agenda_text(uid, tz)
        except Exception as e:
            print("agenda error:", repr(e)[:300])
            agenda = ""

        system = build_system_prompt(
            name=prof.get("display_name"),
            persona=prof.get("persona"),
            lang=lang,
            memories=memories,
            sources=sources,
            today=today,
            agenda=agenda or None,
            actions_note=actions.actions_note(done_actions) or None,
            job_note=job_note,
        )
        user_content = with_context(text, attachments, DOC_CHARS)
        messages = [{"role": "system", "content": system}] + hist + [{"role": "user", "content": user_content}]

        parts: list[str] = []
        try:
            for piece in llm.stream_chat(messages):
                parts.append(piece)
                yield sse({"type": "delta", "text": piece})
        except Exception as e:
            print("llm error:", repr(e)[:300])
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
            print("save error:", repr(e)[:300])

        yield sse({"type": "done", "conversation_id": cid})

        try:
            mem.extract_and_save(uid, cid, text, memories)
        except Exception as e:
            print("memory error:", repr(e)[:300])

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
