import datetime as dt
import json
from zoneinfo import ZoneInfo

from .groq_service import complete_json
from .supabase_client import db

DEFAULT_TZ = "Africa/Luanda"

ROUTER_PROMPT = """És o router do ALX-IA. Analisa a última mensagem do utilizador e decide duas coisas.

1) "search": precisa de pesquisa web em tempo real?
   Pesquisa SÓ quando a resposta depende de informação actual ou factual que muda: notícias, preços, câmbios, clima, resultados de jogos, eventos recentes, versões de software, pessoas/cargos actuais, ou factos que não conheces com certeza.
   NÃO pesquises para: conversa casual, escrita criativa, código, matemática, traduções, resumos de texto fornecido, conselhos gerais, factos intemporais, nem pedidos de lembretes/tarefas/compras.
   "query": consulta curta e específica (vazia se search=false).

2) "actions": o utilizador PEDIU EXPLICITAMENTE para criar algo? Tipos possíveis:
   - {"type":"reminder","title":"...","remind_at":"ISO 8601 com offset"}  ex.: "lembra-me amanhã às 9h de ligar ao João"
   - {"type":"task","title":"..."}  ex.: "adiciona às tarefas: pagar a renda"
   - {"type":"shopping","items":["leite","pão"]}  ex.: "põe leite e pão na lista de compras"
   Só cria acções com pedidos claros ("lembra-me", "adiciona às tarefas", "põe na lista de compras", "acrescenta…"). Perguntas sobre lembretes/tarefas existentes, ou conversa sobre o tema, NÃO são acções. Em dúvida, não cries.
   Para lembretes: o título é curto e no imperativo/infinitivo ("Ligar ao João"). Converte datas relativas ("amanhã", "daqui a 2 horas", "sexta", "dia 5") para ISO 8601 completo com o offset do fuso. Se a hora não for dita, usa 09:00. Se não houver data nem hora clara, não cries o lembrete.

Contexto: agora é __NOW__ (fuso __TZ__, offset __OFFSET__).
Devolve APENAS JSON: {"search": true|false, "query": "", "actions": []}"""


def get_tz(name: str | None) -> tuple[ZoneInfo, str]:
    for candidate in (name, DEFAULT_TZ):
        try:
            if candidate:
                return ZoneInfo(candidate), candidate
        except Exception:
            continue
    return ZoneInfo("UTC"), "UTC"


def route(text: str, recent: list[dict], tz: ZoneInfo, tz_name: str, allow_search: bool = True) -> dict:
    now = dt.datetime.now(tz)
    offset = now.strftime("%z")
    offset = f"{offset[:3]}:{offset[3:]}" if len(offset) == 5 else offset
    system = (
        ROUTER_PROMPT.replace("__NOW__", now.strftime("%Y-%m-%d %H:%M, %A"))
        .replace("__TZ__", tz_name)
        .replace("__OFFSET__", offset)
    )
    data = complete_json(system, json.dumps({"recent": recent, "message": text}, ensure_ascii=False))
    acts = data.get("actions")
    return {
        "search": bool(data.get("search")) and allow_search,
        "query": str(data.get("query") or "").strip(),
        "actions": acts if isinstance(acts, list) else [],
    }


def _parse_when(value, tz: ZoneInfo) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None
    return d if d.tzinfo else d.replace(tzinfo=tz)


def run_actions(uid: str, items: list, tz: ZoneInfo) -> list[dict]:
    """Executa as acções pedidas e devolve o resumo do que foi mesmo criado."""
    now = dt.datetime.now(tz)
    done: list[dict] = []
    for a in items[:6]:
        if not isinstance(a, dict):
            continue
        kind = a.get("type")
        try:
            if kind == "reminder":
                title = str(a.get("title") or "").strip()[:200]
                when = _parse_when(a.get("remind_at"), tz)
                if not title or not when or when < now - dt.timedelta(minutes=1):
                    continue
                db.table("reminders").insert({"user_id": uid, "title": title, "remind_at": when.isoformat()}).execute()
                done.append({"type": "reminder", "title": title, "when": when.astimezone(tz).strftime("%d/%m/%Y %H:%M")})
            elif kind == "task":
                title = str(a.get("title") or "").strip()[:200]
                if not title:
                    continue
                db.table("tasks").insert({"user_id": uid, "list": "todo", "title": title}).execute()
                done.append({"type": "task", "title": title})
            elif kind == "shopping":
                names = [str(i).strip()[:120] for i in (a.get("items") or []) if str(i).strip()][:30]
                if not names:
                    continue
                db.table("tasks").insert([{"user_id": uid, "list": "shopping", "title": n} for n in names]).execute()
                done.append({"type": "shopping", "items": names})
        except Exception as e:
            print("action error:", repr(e)[:300])
    return done


def actions_note(done: list[dict]) -> str:
    lines = []
    for d in done:
        if d["type"] == "reminder":
            lines.append(f"- Lembrete criado: «{d['title']}» para {d['when']}")
        elif d["type"] == "task":
            lines.append(f"- Tarefa criada: «{d['title']}»")
        elif d["type"] == "shopping":
            lines.append(f"- Adicionado à lista de compras: {', '.join(d['items'])}")
    return "\n".join(lines)


def agenda_text(uid: str, tz: ZoneInfo) -> str:
    lines: list[str] = []
    reminders = (
        db.table("reminders").select("title,remind_at").eq("user_id", uid).eq("done", False).order("remind_at").limit(10).execute().data or []
    )
    for r in reminders:
        try:
            when = dt.datetime.fromisoformat(r["remind_at"].replace("Z", "+00:00")).astimezone(tz).strftime("%d/%m/%Y %H:%M")
        except Exception:
            when = r["remind_at"]
        lines.append(f"- Lembrete: {r['title']} ({when})")
    tasks = db.table("tasks").select("title,list").eq("user_id", uid).eq("done", False).order("created_at").limit(40).execute().data or []
    todo = [t["title"] for t in tasks if t["list"] == "todo"][:20]
    shop = [t["title"] for t in tasks if t["list"] == "shopping"][:30]
    if todo:
        lines.append("- Tarefas por fazer: " + "; ".join(todo))
    if shop:
        lines.append("- Lista de compras: " + "; ".join(shop))
    return "\n".join(lines)
