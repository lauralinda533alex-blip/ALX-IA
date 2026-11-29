import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from services.auth import current_user
from services.stt_service import transcribe
from services.supabase_client import db

router = APIRouter(prefix="/api")

MAX_AUDIO_BYTES = 25 * 1024 * 1024


@router.post("/transcribe")
def transcribe_audio(
    file: UploadFile = File(...),
    language: str | None = Form(None),
    user=Depends(current_user),
):
    data = file.file.read()
    if not data:
        raise HTTPException(400, "Áudio vazio")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Áudio demasiado grande (máx. 25 MB)")
    name = file.filename or "audio.webm"
    try:
        text = transcribe(data, name, language)
    except Exception:
        raise HTTPException(502, "Não consegui transcrever o áudio")

    # guarda uma cópia do áudio (tabela uploads)
    try:
        ext = name.rsplit(".", 1)[-1][:5] if "." in name else "webm"
        mime = (file.content_type or "audio/webm").split(";")[0]
        path = f"{user.id}/{uuid.uuid4().hex}.{ext}"
        db.storage.from_("uploads").upload(path, data, {"content-type": mime})
        db.table("uploads").insert(
            {"user_id": user.id, "kind": "audio", "storage_path": path, "mime_type": mime, "size_bytes": len(data)}
        ).execute()
    except Exception as e:
        print("audio save error:", repr(e)[:300])

    return {"text": text}
