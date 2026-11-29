import { useEffect, useState } from "react";
import { api } from "../lib/api";

const fmt = (iso) => new Date(iso).toLocaleString([], { dateStyle: "short", timeStyle: "short" });

export default function RemindersPage() {
  const [items, setItems] = useState([]);
  const [title, setTitle] = useState("");
  const [when, setWhen] = useState("");
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "denied");

  const load = () => api("/api/reminders").then(setItems).catch(console.error);
  useEffect(() => { load(); }, []);

  async function add() {
    if (!title.trim() || !when) return;
    await api("/api/reminders", { method: "POST", body: JSON.stringify({ title, remind_at: new Date(when).toISOString() }) });
    setTitle("");
    setWhen("");
    load();
  }
  async function toggle(r) {
    await api(`/api/reminders/${r.id}`, { method: "PATCH", body: JSON.stringify({ done: !r.done }) });
    load();
  }
  async function remove(r) {
    await api(`/api/reminders/${r.id}`, { method: "DELETE" });
    load();
  }

  const pending = items.filter((r) => !r.done);
  const done = items.filter((r) => r.done).reverse();
  const overdue = (r) => new Date(r.remind_at).getTime() < Date.now();

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6">
      <div className="mx-auto max-w-2xl space-y-4">
        <div>
          <h2 className="text-xl font-semibold">Lembretes</h2>
          <p className="text-sm text-white/50">Os avisos aparecem com a app aberta. Também podes pedir no chat: «lembra-me amanhã às 9h de…».</p>
          {perm === "default" && (
            <button onClick={() => Notification.requestPermission().then(setPerm)} className="mt-2 rounded-lg bg-white/10 px-3 py-1.5 text-sm hover:bg-white/20">🔔 Ativar notificações do navegador</button>
          )}
        </div>
        <div className="space-y-2 rounded-xl border border-white/10 bg-[#141821] p-3">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="O que queres que te lembre?"
            className="w-full rounded-lg border border-white/10 bg-[#0b0d12] px-3 py-2 outline-none focus:border-indigo-400" />
          <div className="flex gap-2">
            <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)}
              className="min-w-0 flex-1 rounded-lg border border-white/10 bg-[#0b0d12] px-3 py-2 outline-none focus:border-indigo-400" />
            <button onClick={add} className="rounded-lg bg-indigo-500 px-4 text-sm font-medium hover:bg-indigo-400">Adicionar</button>
          </div>
        </div>
        {pending.length === 0 && <p className="py-6 text-center text-white/40">Sem lembretes pendentes.</p>}
        <ul className="space-y-2">
          {pending.map((r) => (
            <li key={r.id} className="flex items-center gap-3 rounded-xl border border-white/10 bg-[#141821] p-3">
              <button onClick={() => toggle(r)} className="h-5 w-5 shrink-0 rounded border border-white/30" title="Marcar como feito" />
              <div className="min-w-0 flex-1">
                <div className="truncate">{r.title}</div>
                <div className={`text-xs ${overdue(r) ? "text-amber-300" : "text-white/40"}`}>⏰ {fmt(r.remind_at)}</div>
              </div>
              <button onClick={() => remove(r)} className="text-sm text-white/40 hover:text-red-400">Apagar</button>
            </li>
          ))}
        </ul>
        {done.length > 0 && (
          <>
            <h3 className="pt-2 text-sm font-medium text-white/50">Concluídos</h3>
            <ul className="space-y-2">
              {done.map((r) => (
                <li key={r.id} className="flex items-center gap-3 rounded-xl border border-white/5 bg-[#10131a] p-3 text-white/40">
                  <button onClick={() => toggle(r)} className="h-5 w-5 shrink-0 rounded border border-emerald-400/60 bg-emerald-400/30 text-[10px] text-white" title="Reabrir">✓</button>
                  <div className="min-w-0 flex-1">
                    <div className="truncate line-through">{r.title}</div>
                    <div className="text-xs">{fmt(r.remind_at)}</div>
                  </div>
                  <button onClick={() => remove(r)} className="text-sm hover:text-red-400">Apagar</button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
