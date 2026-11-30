import mimetypes

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from services import agent
from services.auth import current_user

router = APIRouter(prefix="/api")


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
