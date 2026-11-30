"""Trabalhos do agente em segundo plano.

O estado de cada trabalho vive na tabela agent_jobs (máquina de estados: writing -> running -> done/failed).
Um trabalhador corre numa thread do servidor, mas qualquer pedido (abrir a conversa, o aviso do GitHub Actions,
o arranque do servidor) pode retomá-lo: a reserva (lock) expira sozinha, por isso sobrevive a fechares a app,
a reinicios e ao 'sono' do Render.
"""

import datetime as dt
import json
import threading
import time

from . import agent
from . import groq_service as llm
from . import memory as mem
from .actions import get_tz
from .config import FALLBACK_MODEL, MAIN_MODEL
from .prompts import build_system_prompt
from .supabase_client import db

ACTIVE = ["writing", "running"]
TERMINAL = ("done", "failed")
LOCK_S = 180
POLL_S = 8
JOB_DEADLINE_S = 45 * 60

_threads: set[str] = set()
_tlock = threading.Lock()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------- base de dados ----------
def create(uid: str, cid: str, request: str, language: str, tz: str, prev_job_id: str | None) -> dict:
    return (
        db.table("agent_jobs")
        .insert(
            {
                "user_id": uid,
                "conversation_id": cid,
                "request": request,
                "language": language,
                "tz": tz,
                "prev_workspace_job_id": prev_job_id,
                "status_text": "⚙️ A preparar o trabalho…",
            }
        )
        .execute()
        .data[0]
    )


def load(job_id: str) -> dict | None:
    rows = db.table("agent_jobs").select("*").eq("id", job_id).limit(1).execute().data
    return rows[0] if rows else None


def _update(job_id: str, **fields) -> None:
    fields["updated_at"] = _now().isoformat()
    db.table("agent_jobs").update(fields).eq("id", job_id).execute()


def active_for_user(uid: str) -> list[dict]:
    return (
        db.table("agent_jobs")
        .select("id,title,status_text,conversation_id")
        .eq("user_id", uid)
        .in_("state", ACTIVE)
        .execute()
        .data
        or []
    )


def active_for_conversation(uid: str, cid: str) -> list[dict]:
    rows = (
        db.table("agent_jobs")
        .select("id,state,status_text,title,attempt")
        .eq("user_id", uid)
        .eq("conversation_id", cid)
        .in_("state", ACTIVE)
        .execute()
        .data
        or []
    )
    for r in rows:
        kick(r["id"])  # se o trabalhador morreu (reinício/sono), retoma
    return rows


def notify(workspace_job_id: str) -> None:
    """Chamado pelo GitHub Actions quando um job termina (acorda o servidor e retoma o trabalho)."""
    if not agent.JOB_ID.match(workspace_job_id or ""):
        return
    rows = db.table("agent_jobs").select("id,state").eq("workspace_job_id", workspace_job_id).limit(1).execute().data
    if rows and rows[0]["state"] in ACTIVE:
        kick(rows[0]["id"])


def resume_all() -> None:
    """No arranque do servidor: retoma tudo o que ficou a meio."""
    try:
        rows = db.table("agent_jobs").select("id").in_("state", ACTIVE).execute().data or []
        for r in rows:
            kick(r["id"])
    except Exception as e:
        print("resume_all error:", repr(e)[:300])


# ---------- reserva (um trabalhador de cada vez) ----------
def _claim(job_id: str) -> bool:
    try:
        res = db.rpc("claim_agent_job", {"p_id": job_id, "p_seconds": LOCK_S}).execute()
        return bool(res.data)
    except Exception as e:
        print("claim error:", repr(e)[:300])
        return False


def _extend(job_id: str) -> None:
    _update(job_id, lock_until=(_now() + dt.timedelta(seconds=LOCK_S)).isoformat())


def _release(job_id: str) -> None:
    _update(job_id, lock_until=None)


def kick(job_id: str) -> None:
    with _tlock:
        if job_id in _threads:
            return
        _threads.add(job_id)
    threading.Thread(target=_drive_thread, args=(job_id,), daemon=True).start()


def _drive_thread(job_id: str) -> None:
    try:
        drive(job_id)
    except Exception as e:
        print("drive error:", repr(e)[:300])
    finally:
        with _tlock:
            _threads.discard(job_id)


def drive(job_id: str) -> None:
    if not _claim(job_id):
        return  # já há outro trabalhador a tratar disto
    try:
        while True:
            job = load(job_id)
            if not job or job["state"] in TERMINAL:
                return
            if (_now() - _ts(job["created_at"])).total_seconds() > JOB_DEADLINE_S:
                _fail(job, "O trabalho demorou demasiado e foi cancelado.")
                return
            if _step(job) == "wait":
                time.sleep(POLL_S)
            _extend(job_id)
    finally:
        try:
            _release(job_id)
        except Exception:
            pass


# ---------- máquina de estados ----------
def _consume(gen):
    try:
        while True:
            next(gen)
    except StopIteration as stop:
        return stop.value


def _step(job: dict) -> str:
    if job["state"] == "writing":
        return _write(job)
    if job["state"] == "running":
        return _check(job)
    return "wait"


def _history(job: dict, limit: int = 6) -> list[dict]:
    rows = (
        db.table("messages")
        .select("role,content,created_at")
        .eq("conversation_id", job["conversation_id"])
        .lt("created_at", job["created_at"])
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )
    hist = [{"role": r["role"], "content": r["content"]} for r in reversed(rows) if r["role"] in ("user", "assistant")]
    if hist and hist[-1]["role"] == "user":
        hist.pop()  # o pedido actual já vai no fim da mensagem ao agente
    return hist


def _write(job: dict) -> str:
    jid, uid, attempt = job["id"], job["user_id"], job["attempt"]
    label = f"(tentativa {attempt}/{agent.MAX_ATTEMPTS})"
    msgs = job.get("messages")
    if not msgs:
        previous = ""
        prev_id = job.get("prev_workspace_job_id")
        if prev_id and agent.owns(prev_id, uid):
            try:
                previous = agent.load_previous(prev_id)
            except Exception as e:
                print("previous job error:", repr(e)[:200])
        msgs = [
            {"role": "system", "content": agent.AGENT_SYSTEM},
            {"role": "user", "content": agent._user_message(job["request"], _history(job), previous)},
        ]

    _update(jid, status_text="⚙️ A escrever o código…" if attempt == 1 else f"🔧 A corrigir o erro {label}…")
    text = _consume(agent._generate(msgs)) or ""
    title, files = agent.parse(text)

    if "run.sh" not in files:
        if attempt >= agent.MAX_ATTEMPTS:
            _fail(job, "Não consegui gerar ficheiros válidos para executar.")
            return "continue"
        msgs += [
            {"role": "assistant", "content": text[:4000]},
            {"role": "user", "content": "Formato inválido: falta o ficheiro run.sh. Responde só com `TITLE:` e blocos <<<FILE caminho>>> ... <<<END>>>."},
        ]
        _update(jid, messages=msgs, attempt=attempt + 1)
        return "continue"

    wid = agent.new_id(uid)
    _update(jid, status_text="🚀 A enviar para o ambiente de execução…")
    try:
        agent.submit(wid, title, files)
    except Exception as e:
        print("submit error:", repr(e)[:300])
        _fail(
            job,
            f"Não consegui enviar o trabalho para o ambiente de execução ({str(e)[:200]}). Sugere verificar o GITHUB_TOKEN (acesso ao repositório alx-workspace com permissão de Contents: leitura e escrita).",
        )
        return "continue"

    msgs.append({"role": "assistant", "content": text[:12000]})
    _update(
        jid,
        state="running",
        workspace_job_id=wid,
        title=title,
        messages=msgs,
        submitted_at=_now().isoformat(),
        status_text=f"⏳ A executar no ambiente… {label}",
    )
    return "continue"


def _check(job: dict) -> str:
    jid, wid, attempt = job["id"], job["workspace_job_id"], job["attempt"]
    label = f"(tentativa {attempt}/{agent.MAX_ATTEMPTS})"
    elapsed = (_now() - _ts(job["submitted_at"])).total_seconds() if job.get("submitted_at") else 0

    try:
        raw = agent._get_raw(f"results/{wid}/status.json")
    except Exception as e:
        print("poll error:", repr(e)[:200])
        raw = None

    if not raw:
        if elapsed > agent.MAX_WAIT_S:
            _finish(job, "timeout", {}, "", [])
            return "continue"
        _update(jid, status_text=f"⏳ A executar no ambiente… {int(elapsed)}s {label}")
        return "wait"

    try:
        status = json.loads(raw)
    except Exception:
        return "wait"

    log_tail, files = "", []
    try:
        log_raw = agent._get_raw(f"results/{wid}/log.txt")
        log_tail = (log_raw or b"").decode(errors="replace")[-6000:]
        files = agent.list_outputs(wid)
    except Exception as e:
        print("results read error:", repr(e)[:200])

    if status.get("status") == "success" or attempt >= agent.MAX_ATTEMPTS:
        _finish(job, status.get("status", "failure"), status, log_tail, files)
        return "continue"

    msgs = (job.get("messages") or []) + [
        {
            "role": "user",
            "content": f"O job falhou (código {status.get('exit_code')}). Fim do log:\n{log_tail}\n\nCorrige a causa e devolve TODOS os ficheiros de novo, no mesmo formato.",
        }
    ]
    _update(jid, state="writing", messages=msgs, attempt=attempt + 1, status_text="🔧 Erro encontrado, a corrigir…")
    return "continue"


# ---------- resultado final ----------
def _final_answer(job: dict, note: str) -> tuple[str, str]:
    uid = job["user_id"]
    prof = (db.table("profiles").select("language,display_name,persona").eq("id", uid).limit(1).execute().data or [{}])[0]
    lang = job.get("language") or prof.get("language") or "pt-AO"
    tz, tz_name = get_tz(job.get("tz"))
    today = _now().astimezone(tz).strftime("%A, %d/%m/%Y %H:%M") + f" (fuso {tz_name})"
    try:
        memories = mem.load(uid)
    except Exception:
        memories = []

    system = build_system_prompt(
        name=prof.get("display_name"),
        persona=prof.get("persona"),
        lang=lang,
        memories=memories,
        sources=[],
        today=today,
        job_note=note,
    )
    rows = (
        db.table("messages")
        .select("role,content")
        .eq("conversation_id", job["conversation_id"])
        .order("created_at", desc=True)
        .limit(8)
        .execute()
        .data
        or []
    )
    hist = [{"role": r["role"], "content": r["content"]} for r in reversed(rows) if r["role"] in ("user", "assistant")]
    messages = (
        [{"role": "system", "content": system}]
        + hist
        + [{"role": "user", "content": "[Sistema] O trabalho em segundo plano terminou. Envia agora ao utilizador o resultado, com base na secção «Execução»."}]
    )
    for model in (MAIN_MODEL, FALLBACK_MODEL):
        try:
            res = llm.client.chat.completions.create(
                model=model, messages=messages, temperature=0.6, max_tokens=3000, **llm._extra(model, "low")
            )
            text = (res.choices[0].message.content or "").strip()
            if text:
                return text, lang
        except Exception as e:
            print(f"final answer error ({model}):", repr(e)[:300])
    return "O trabalho terminou. Os resultados estão no cartão acima.", lang


def _deliver(job: dict, note: str, jobinfo: dict | None, state: str) -> None:
    answer, lang = _final_answer(job, note)
    db.table("messages").insert(
        {
            "conversation_id": job["conversation_id"],
            "user_id": job["user_id"],
            "role": "assistant",
            "content": answer,
            "language": lang,
            "attachments": [{"kind": "job", **jobinfo}] if jobinfo else None,
        }
    ).execute()
    db.table("conversations").update({"updated_at": _now().isoformat()}).eq("id", job["conversation_id"]).execute()
    _update(job["id"], state=state, result=jobinfo, status_text="Concluído" if state == "done" else "Falhou")


def _finish(job: dict, status: str, status_obj: dict, log_tail: str, files: list[dict]) -> None:
    jobinfo = {
        "id": job["workspace_job_id"],
        "title": job.get("title") or "Trabalho",
        "status": status if status in ("success", "failure", "timeout") else "failure",
        "attempts": job["attempt"],
        "files": files,
        "run_url": status_obj.get("run_url"),
    }
    _deliver(job, agent._note(jobinfo, log_tail), jobinfo, "done")


def _fail(job: dict, reason: str) -> None:
    note = f"A execução em segundo plano FALHOU: {reason} Explica com honestidade ao utilizador e pergunta se quer tentar de novo ou reformular o pedido."
    try:
        _deliver(job, note, None, "failed")
    except Exception as e:
        print("fail deliver error:", repr(e)[:300])
        _update(job["id"], state="failed", status_text="Falhou")
