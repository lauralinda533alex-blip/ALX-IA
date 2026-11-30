import mimetypes

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from services import agent, agent_jobs
from services.auth import current_user
from services.supabase_client import db

router = APIRouter(prefix="/api")


class NotifyIn(BaseModel):
    job_id: str


@router.get("/jobs/{job_id}/file")
def job_file(job_id: str, path: str, user=Depends(current_user)):
    """Entrega um ficheiro gerado por um job (o repositório é privado, por isso passa por aqui)."""
    if not agent.enabled():
        raise HTTPException(503, "Ambiente de execução não configurado")
    if not agent.owns(job_id, user.id):
        raise HTTPException(404, "Job não encontrado")
    rel = agent.safe_rel(path)
    if not rel or not rel.startswith("out/"):
        raise HTTPException(400, "Caminho inválido")
    try:
        data = agent.read_result_file(job_id, rel)
    except Exception as e:
        print("job file error:", repr(e)[:200])
        raise HTTPException(502, "Não consegui obter o ficheiro")
    if data is None:
        raise HTTPException(404, "Ficheiro não encontrado")
    name = rel.rsplit("/", 1)[-1]
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "private, max-age=3600"},
    )


@router.get("/conversations/{cid}/jobs")
def conversation_jobs(cid: str, user=Depends(current_user)):
    """Trabalhos em curso nesta conversa (e retoma os que ficaram a meio)."""
    rows = db.table("conversations").select("id").eq("id", cid).eq("user_id", user.id).limit(1).execute().data
    if not rows:
        raise HTTPException(404, "Conversa não encontrada")
    return agent_jobs.active_for_conversation(user.id, cid)


@router.post("/jobs/notify")
def job_notify(body: NotifyIn):
    """O GitHub Actions chama isto quando um job termina. Não precisa de autenticação: só retoma um trabalho
    que já existe (os resultados são sempre lidos do repositório, nunca deste pedido)."""
    agent_jobs.notify(body.job_id)
    return {"ok": True}
