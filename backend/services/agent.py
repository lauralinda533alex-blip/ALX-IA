"""Agente de execução: o modelo escreve um job, corre-o no GitHub Actions (repo alx-workspace),
lê o log, corrige se falhar e devolve os ficheiros gerados."""

import base64
import datetime as dt
import json
import re
import secrets
import time

import httpx

from . import groq_service as llm
from .config import FALLBACK_MODEL, MAIN_MODEL, env

TOKEN = env("GITHUB_TOKEN")
REPO = env("WORKSPACE_REPO", "lauralinda533alex-blip/alx-workspace")
API = "https://api.github.com"

MAX_ATTEMPTS = 3
MAX_WAIT_S = 14 * 60
POLL_S = 6

AGENT_SYSTEM = """És o motor de execução do ALX-IA. Escreves os ficheiros de um job que corre num Ubuntu 24 (GitHub Actions: 2 CPUs, 7 GB de RAM, SEM GPU, SEM ecrã, com internet e sudo, limite de ~35 minutos).

Ambiente:
- O job executa `bash run.sh` dentro da pasta do job. Todos os ficheiros que escreveres ficam nessa pasta.
- Guarda TODOS os resultados que o utilizador deve receber (imagens, vídeos, modelos .glb/.fbx, builds, relatórios, notebooks) na pasta `$OUT`. Ficheiros com mais de 20 MB não são devolvidos por inteiro.
- Comandos prontos: `install-blender` (Blender headless; `BLENDER_VERSION=4.2.3 install-blender` para uma versão exacta) e `install-godot` (Godot headless; `install-godot --templates` instala também os export templates para exportar jogos; `GODOT_VERSION=4.3-stable` para uma versão exacta). Python 3, pip, node, jq, git e curl já existem; o resto instala-se com `sudo apt-get install -y` ou `pip install`.
- Blender: `blender -b --python script.py`. Usa Cycles em CPU com poucas amostras e resolução moderada para ser rápido (EEVEE não funciona sem GPU/ecrã). Para animações, renderiza poucos frames e junta com ffmpeg (`sudo apt-get install -y ffmpeg`).
- Godot: `godot --headless ...`. Cria o projecto (project.godot, cenas, scripts) por ficheiros e valida-o a correr em headless; se for para exportar, usa `install-godot --templates` e `godot --headless --export-release`.
- Se o utilizador pedir um notebook do Google Colab, cria um .ipynb válido em `$OUT` (o sistema dá-lhe o link para abrir no Colab).
- Começa o run.sh com `set -euo pipefail`. Imprime o progresso com echo e falha cedo com mensagens claras.
- Não uses segredos nem tokens e não mexas no repositório git.

Formato de resposta (obrigatório, sem texto fora disto):
A primeira linha é `TITLE: <título curto>`.
Depois, um bloco por ficheiro (caminhos relativos à pasta do job; inclui sempre run.sh):
<<<FILE run.sh>>>
conteúdo do ficheiro
<<<END>>>
<<<FILE scene.py>>>
conteúdo do ficheiro
<<<END>>>
Sem cercas de código (```) dentro dos blocos. Em cada nova tentativa devolve TODOS os ficheiros outra vez."""

BUILD_PROMPT = """Decide se a mensagem do utilizador pede que EXECUTES algo num ambiente de execução (máquina Linux com Blender, Godot, Python, ffmpeg, etc.) para produzir ficheiros ou resultados reais: renders ou modelos 3D (Blender), jogos ou projectos Godot, processar ou converter ficheiros, gerar imagens/vídeo/áudio por código, correr/testar/compilar código, gráficos ou análises que precisem de correr código, criar um notebook para o Google Colab, ou quando pede explicitamente para usar o ambiente, workspace ou Codespaces.
build=false para: conversa, perguntas, explicações, pedir só código ou exemplo para ler, páginas HTML simples, escrita, traduções, resumos, lembretes, tarefas e compras. Em dúvida, false.
Se "has_previous_job" for true e o utilizador está a pedir uma alteração ou continuação do trabalho anterior (ex.: «muda a cor para vermelho», «agora exporta em mp4»), build=true.
Devolve APENAS JSON: {"build": true|false}"""

# Palavras que justificam gastar uma chamada ao modelo para confirmar a intenção.
KEYWORDS = re.compile(
    r"blender|godot|render|3d|mesh|modelo|anima|vídeo|video|ffmpeg|python|script|executa|\bcorre\b|\broda\b|testa|compila|build|exporta|converte|instala|workspace|codespace|colab|ambiente|\bgera|ficheiro|arquivo|csv|planilha|gráfico|grafico|jogo|game|sprite|textura|notebook",
    re.I,
)

FILE_RE = re.compile(r"<<<FILE\s+([^\s>]+)>>>\r?\n(.*?)\r?\n?<<<END>>>", re.S)
SAFE_PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-/]{0,150}$")
JOB_ID = re.compile(r"^[a-f0-9]{8}-\d{6}-\d{6}-[a-f0-9]{4}$")


# ---------- utilitários ----------
def enabled() -> bool:
    return bool(TOKEN and REPO)


def _h(raw: bool = False) -> dict:
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def new_id(uid: str) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    return f"{uid[:8].lower()}-{now:%y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def owns(job_id: str, uid: str) -> bool:
    return bool(JOB_ID.match(job_id or "")) and job_id.startswith(uid[:8].lower())


def safe_rel(path: str | None) -> str | None:
    p = (path or "").strip().lstrip("./")
    if not SAFE_PATH.match(p) or p.endswith("/"):
        return None
    if any(s in ("", "..") for s in p.split("/")):
        return None
    return p


def kind_of(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in ("png", "jpg", "jpeg", "webp", "gif"):
        return "image"
    if ext in ("mp4", "webm", "mov"):
        return "video"
    return "file"


def _strip_fence(body: str) -> str:
    b = body.strip("\n")
    m = re.match(r"^```[A-Za-z0-9_+-]*\n(.*?)\n?```\s*$", b, re.S)
    return m.group(1) if m else body


def parse(text: str) -> tuple[str, dict[str, str]]:
    m = re.search(r"^TITLE:\s*(.+)$", text, re.M)
    title = (m.group(1).strip() if m else "Trabalho")[:80]
    files: dict[str, str] = {}
    for path, body in FILE_RE.findall(text):
        rel = safe_rel(path)
        if not rel or rel.split("/")[0] == "READY" or len(files) >= 12 or len(body) > 200_000:
            continue
        files[rel] = _strip_fence(body)
    return title, files


# ---------- GitHub (repositório alx-workspace) ----------
def _put(path: str, content: bytes, message: str) -> None:
    url = f"{API}/repos/{REPO}/contents/{path}"
    body = {"message": message, "content": base64.b64encode(content).decode(), "branch": "main"}
    last = None
    for i in range(4):
        r = httpx.put(url, headers=_h(), json=body, timeout=30)
        if r.status_code in (200, 201):
            return
        last = r
        if r.status_code in (409, 502, 503):  # conflito com outro commit a decorrer: tenta de novo
            time.sleep(1.5 * (i + 1))
            continue
        break
    raise RuntimeError(f"GitHub {last.status_code}: {last.text[:200]}")


def submit(job_id: str, title: str, files: dict[str, str]) -> None:
    for rel, body in files.items():
        _put(f"jobs/{job_id}/{rel}", body.encode(), f"job {job_id}: {rel} [skip ci]")
    # READY por último: é isto que dispara o workflow
    _put(f"jobs/{job_id}/READY", title.encode(), f"job {job_id}: pronto")


def _get_raw(path: str) -> bytes | None:
    r = httpx.get(f"{API}/repos/{REPO}/contents/{path}", headers=_h(raw=True), params={"ref": "main"}, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.content


def _list_dir(path: str) -> list[dict]:
    r = httpx.get(f"{API}/repos/{REPO}/contents/{path}", headers=_h(), params={"ref": "main"}, timeout=30)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


def read_result_file(job_id: str, rel: str) -> bytes | None:
    return _get_raw(f"results/{job_id}/{rel}")


def list_outputs(job_id: str) -> list[dict]:
    out: list[dict] = []
    prefix = f"results/{job_id}/"

    def walk(sub: str, depth: int):
        for it in _list_dir(prefix + sub):
            if len(out) >= 40:
                return
            rel = it["path"][len(prefix):]
            if it["type"] == "dir" and depth < 3:
                walk(rel, depth + 1)
            elif it["type"] == "file":
                out.append({"name": it["name"], "path": rel, "size": it.get("size", 0), "kind": kind_of(it["name"])})

    walk("out", 1)
    return out


def load_previous(job_id: str | None) -> str:
    """Ficheiros de texto do trabalho anterior da conversa (para pedidos de alteração)."""
    if not job_id or not JOB_ID.match(job_id):
        return ""
    parts, total = [], 0
    for it in _list_dir(f"jobs/{job_id}"):
        if it["type"] != "file" or it["name"] == "READY" or it.get("size", 0) > 25_000:
            continue
        raw = _get_raw(f"jobs/{job_id}/{it['name']}")
        if not raw:
            continue
        try:
            txt = raw.decode()
        except Exception:
            continue
        total += len(txt)
        if total > 60_000:
            break
        parts.append(f"<<<FILE {it['name']}>>>\n{txt}\n<<<END>>>")
    return "\n".join(parts)


# ---------- modelo ----------
def wants_build(text: str, recent: list[dict], has_previous_job: bool) -> bool:
    if not KEYWORDS.search(text) and not has_previous_job:
        return False
    data = llm.complete_json(
        BUILD_PROMPT,
        json.dumps({"recent": recent, "message": text, "has_previous_job": has_previous_job}, ensure_ascii=False),
    )
    return bool(data.get("build"))


def _generate(messages: list[dict]):
    """Gera os ficheiros do job. Faz yield de 'ping' para manter a ligação viva; devolve o texto."""
    last: Exception | None = None
    for model in (MAIN_MODEL, FALLBACK_MODEL):
        parts: list[str] = []
        try:
            stream = llm.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.3,
                max_tokens=14000,
                stream=True,
                **llm._extra(model, "medium"),
            )
            n = 0
            for chunk in stream:
                n += 1
                if n % 30 == 0:
                    yield {"type": "ping"}
                if not chunk.choices:
                    continue
                piece = chunk.choices[0].delta.content
                if piece:
                    parts.append(piece)
            text = "".join(parts)
            if text.strip():
                return text
        except Exception as e:
            print(f"agent generate error ({model}):", repr(e)[:300])
            last = e
    raise last or RuntimeError("o modelo não respondeu")


def _wait(job_id: str):
    start = time.time()
    while time.time() - start < MAX_WAIT_S:
        time.sleep(POLL_S)
        try:
            raw = _get_raw(f"results/{job_id}/status.json")
        except Exception as e:
            print("poll error:", repr(e)[:200])
            raw = None
        if raw:
            try:
                return json.loads(raw)
            except Exception:
                pass
        yield {"type": "status", "text": f"⏳ A executar no ambiente… {int(time.time() - start)}s (instalar e renderizar pode demorar alguns minutos)"}
    return None


def _user_message(request: str, history: list[dict], previous: str) -> str:
    parts = []
    if history:
        convo = "\n".join(f"{m['role']}: {m['content'][:600]}" for m in history if m.get("content"))
        parts.append(f"Conversa recente (contexto):\n{convo}")
    if previous:
        parts.append(
            "Trabalho anterior desta conversa (ficheiros). Se o pedido for uma alteração ou continuação, parte deste código e devolve todos os ficheiros actualizados:\n" + previous
        )
    parts.append(f"Pedido do utilizador:\n{request}")
    return "\n\n".join(parts)


def _note(job: dict, log_tail: str) -> str:
    ok = job["status"] == "success"
    names = ", ".join(f["name"] for f in job["files"]) or "nenhum"
    lines = []
    if ok:
        lines.append(f"Execução: «{job['title']}» — SUCESSO ({job['attempts']} tentativa(s)).")
        lines.append(f"Ficheiros devolvidos ao utilizador (aparecem como cartões por baixo da tua resposta): {names}.")
    else:
        why = "tempo esgotado" if job["status"] == "timeout" else "FALHOU"
        lines.append(f"Execução: «{job['title']}» — {why} após {job['attempts']} tentativa(s).")
        if job["files"]:
            lines.append(f"Ficheiros parciais disponíveis: {names}.")
    for f in job["files"]:
        if f["name"].lower().endswith(".ipynb"):
            lines.append(
                f"Link para abrir o notebook no Google Colab: https://colab.research.google.com/github/{REPO}/blob/main/results/{job['id']}/{f['path']} "
                "(o repositório é privado: na primeira vez o utilizador tem de autorizar o GitHub no Colab)."
            )
    lines.append("Fim do log do job:\n" + (log_tail or "(sem log)"))
    lines.append(
        "Explica de forma clara o que foi feito e o que o utilizador recebeu. Não inventes resultados que não estão no log nem nos ficheiros. "
        "Não colas o código todo (o utilizador pode pedi-lo). Se falhou, diz com honestidade o que falhou e propõe o próximo passo."
    )
    return "\n".join(lines)


def run(*, uid: str, request: str, history: list[dict], previous_job_id: str | None):
    """Gerador: faz yield de eventos SSE (status/ping) e devolve {'job': ..., 'note': ...}."""
    previous = ""
    if previous_job_id and owns(previous_job_id, uid):
        try:
            previous = load_previous(previous_job_id)
        except Exception as e:
            print("previous job error:", repr(e)[:200])

    messages = [
        {"role": "system", "content": AGENT_SYSTEM},
        {"role": "user", "content": _user_message(request, history, previous)},
    ]

    job: dict | None = None
    log_tail = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        label = f"(tentativa {attempt}/{MAX_ATTEMPTS})"
        yield {"type": "status", "text": f"⚙️ A escrever o código {label}…" if attempt == 1 else f"🔧 A corrigir o erro {label}…"}
        text = yield from _generate(messages)
        title, files = parse(text)
        if "run.sh" not in files:
            messages += [
                {"role": "assistant", "content": text[:4000]},
                {"role": "user", "content": "Formato inválido: falta o ficheiro run.sh. Responde só com `TITLE:` e blocos <<<FILE caminho>>> ... <<<END>>>."},
            ]
            continue

        job_id = new_id(uid)
        yield {"type": "status", "text": f"🚀 A enviar para o ambiente de execução {label}…"}
        try:
            submit(job_id, title, files)
        except Exception as e:
            print("submit error:", repr(e)[:300])
            return {
                "job": None,
                "note": f"Não consegui enviar o trabalho para o ambiente de execução ({str(e)[:200]}). Explica com honestidade ao utilizador e sugere verificar o GITHUB_TOKEN (acesso ao repositório alx-workspace com permissão de Contents: leitura e escrita).",
            }

        status = yield from _wait(job_id)
        job = {"id": job_id, "title": title, "status": "timeout", "attempts": attempt, "files": [], "run_url": None}
        if status is None:
            break

        job["status"] = status.get("status", "failure")
        job["run_url"] = status.get("run_url")
        try:
            raw = _get_raw(f"results/{job_id}/log.txt")
            log_tail = (raw or b"").decode(errors="replace")[-6000:]
            job["files"] = list_outputs(job_id)
        except Exception as e:
            print("results read error:", repr(e)[:200])

        if job["status"] == "success":
            break
        messages += [
            {"role": "assistant", "content": text[:12000]},
            {
                "role": "user",
                "content": f"O job falhou (código {status.get('exit_code')}). Fim do log:\n{log_tail}\n\nCorrige a causa e devolve TODOS os ficheiros de novo, no mesmo formato.",
            },
        ]

    if job is None:
        return {
            "job": None,
            "note": "Não consegui gerar ficheiros válidos para executar. Explica com honestidade ao utilizador e pergunta se quer reformular o pedido com mais detalhes.",
        }
    return {"job": job, "note": _note(job, log_tail)}
