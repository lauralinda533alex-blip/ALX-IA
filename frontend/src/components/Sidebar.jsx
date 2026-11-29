import { api } from "../lib/api";
import { supabase } from "../lib/supabase";

const PAGES = [
  ["memories", "🧠 Memórias"],
  ["reminders", "⏰ Lembretes"],
  ["tasks", "✅ Tarefas"],
  ["shopping", "🛒 Compras"],
];

export default function Sidebar({ open, onClose, convs, active, view, onNew, onSelect, onView, onChanged, onDeleted, email }) {
  async function rename(c) {
    const title = window.prompt("Novo nome da conversa:", c.title);
    if (!title?.trim()) return;
    await api(`/api/conversations/${c.id}`, { method: "PATCH", body: JSON.stringify({ title }) });
    onChanged();
  }
  async function remove(c) {
    if (!window.confirm(`Apagar "${c.title}"?`)) return;
    await api(`/api/conversations/${c.id}`, { method: "DELETE" });
    onDeleted(c.id);
  }

  return (
    <>
      {open && <div className="fixed inset-0 z-20 bg-black/60 md:hidden" onClick={onClose} />}
      <aside className={`fixed inset-y-0 left-0 z-30 flex w-72 flex-col border-r border-white/10 bg-[#0e1118] transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="space-y-2 p-3">
          <button onClick={onNew} className="w-full rounded-lg bg-indigo-500 py-2 text-sm font-medium hover:bg-indigo-400">+ Nova conversa</button>
          <div className="grid grid-cols-2 gap-2">
            {PAGES.map(([id, label]) => (
              <button key={id} onClick={() => onView(id)} className={`rounded-lg py-2 text-sm hover:bg-white/10 ${view === id ? "bg-white/10" : "bg-white/5"}`}>{label}</button>
            ))}
          </div>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto px-2">
          {convs.map((c) => (
            <div key={c.id} className={`group flex items-center rounded-lg ${view === "chat" && active === c.id ? "bg-white/10" : "hover:bg-white/5"}`}>
              <button onClick={() => onSelect(c.id)} className="min-w-0 flex-1 truncate px-3 py-2 text-left text-sm">{c.title}</button>
              <button onClick={() => rename(c)} className="px-1 text-xs text-white/40 hover:text-white" title="Renomear">✎</button>
              <button onClick={() => remove(c)} className="px-2 text-xs text-white/40 hover:text-red-400" title="Apagar">✕</button>
            </div>
          ))}
        </nav>
        <div className="border-t border-white/10 p-3 text-xs text-white/50">
          <div className="truncate">{email}</div>
          <button onClick={() => supabase.auth.signOut()} className="mt-1 hover:text-white">Sair</button>
        </div>
      </aside>
    </>
  );
}
