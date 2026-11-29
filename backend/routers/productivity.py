import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from services.auth import current_user
from services.supabase_client import db

router = APIRouter(prefix="/api")

LISTS = {"todo", "shopping"}


def parse_dt(value: str) -> str:
    try:
        d = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        raise HTTPException(400, "Data inválida")
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.isoformat()


# ---------- lembretes ----------
class ReminderIn(BaseModel):
    title: str
    remind_at: str


class ReminderPatch(BaseModel):
    title: str | None = None
    remind_at: str | None = None
    done: bool | None = None


@router.get("/reminders")
def list_reminders(pending: bool = False, user=Depends(current_user)):
    q = db.table("reminders").select("id,title,remind_at,done").eq("user_id", user.id)
    if pending:
        q = q.eq("done", False)
    return q.order("remind_at").limit(300).execute().data


@router.post("/reminders")
def create_reminder(body: ReminderIn, user=Depends(current_user)):
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "Título vazio")
    row = {"user_id": user.id, "title": title[:200], "remind_at": parse_dt(body.remind_at)}
    return db.table("reminders").insert(row).execute().data[0]


@router.patch("/reminders/{rid}")
def update_reminder(rid: str, body: ReminderPatch, user=Depends(current_user)):
    patch: dict = {}
    if body.title is not None:
        patch["title"] = body.title.strip()[:200]
    if body.remind_at is not None:
        patch["remind_at"] = parse_dt(body.remind_at)
    if body.done is not None:
        patch["done"] = body.done
    if not patch:
        raise HTTPException(400, "Nada para actualizar")
    rows = db.table("reminders").update(patch).eq("id", rid).eq("user_id", user.id).execute().data
    if not rows:
        raise HTTPException(404, "Lembrete não encontrado")
    return rows[0]


@router.delete("/reminders/{rid}", status_code=204)
def delete_reminder(rid: str, user=Depends(current_user)):
    db.table("reminders").delete().eq("id", rid).eq("user_id", user.id).execute()


# ---------- tarefas e compras ----------
class TaskIn(BaseModel):
    title: str
    list: str = "todo"
    due_at: str | None = None


class TaskPatch(BaseModel):
    title: str | None = None
    done: bool | None = None


class ClearIn(BaseModel):
    list: str = "todo"


@router.get("/tasks")
def list_tasks(list_: str = Query("todo", alias="list"), user=Depends(current_user)):
    if list_ not in LISTS:
        raise HTTPException(400, "Lista inválida")
    return (
        db.table("tasks")
        .select("id,title,done,list,due_at,created_at")
        .eq("user_id", user.id)
        .eq("list", list_)
        .order("created_at")
        .limit(500)
        .execute()
        .data
    )


@router.post("/tasks")
def create_task(body: TaskIn, user=Depends(current_user)):
    if body.list not in LISTS:
        raise HTTPException(400, "Lista inválida")
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "Título vazio")
    row = {"user_id": user.id, "list": body.list, "title": title[:200]}
    if body.due_at:
        row["due_at"] = parse_dt(body.due_at)
    return db.table("tasks").insert(row).execute().data[0]


@router.post("/tasks/clear")
def clear_done(body: ClearIn, user=Depends(current_user)):
    if body.list not in LISTS:
        raise HTTPException(400, "Lista inválida")
    db.table("tasks").delete().eq("user_id", user.id).eq("list", body.list).eq("done", True).execute()
    return {"ok": True}


@router.patch("/tasks/{tid}")
def update_task(tid: str, body: TaskPatch, user=Depends(current_user)):
    patch: dict = {}
    if body.title is not None:
        patch["title"] = body.title.strip()[:200]
    if body.done is not None:
        patch["done"] = body.done
    if not patch:
        raise HTTPException(400, "Nada para actualizar")
    rows = db.table("tasks").update(patch).eq("id", tid).eq("user_id", user.id).execute().data
    if not rows:
        raise HTTPException(404, "Tarefa não encontrada")
    return rows[0]


@router.delete("/tasks/{tid}", status_code=204)
def delete_task(tid: str, user=Depends(current_user)):
    db.table("tasks").delete().eq("id", tid).eq("user_id", user.id).execute()
