import { useEffect, useState } from "react";
import { api } from "../lib/api";

const META = {
  todo: { title: "Tarefas", placeholder: "Nova tarefa…", empty: "Sem tarefas. 🎉", hint: "Também podes pedir no chat: «adiciona às tarefas: pagar a renda»." },
  shopping: { title: "Lista de compras", placeholder: "Adicionar item…", empty: "A lista está vazia.", hint: "Também podes pedir no chat: «põe leite e pão na lista de compras»." },
};

export default function TasksPage({ list }) {
  const meta = META[list];
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");

  const load = () => api(`/api/tasks?list=${list}`).then(setItems).catch(console.error);
  useEffect(() => { load(); }, [list]);

  async function add() {
    if (!text.trim()) return;
    await api("/api/tasks", { method: "POST", body: JSON.stringify({ title: text, list }) });
    setText("");
    load();
  }
  async function toggle(t) {
    setItems((xs) => xs.map((x) => (x.id === t.id ? { ...x, done: !x.done } : x)));
    await api(`/api/tasks/${t.id}`, { method: "PATCH", body: JSON.stringify({ done: !t.done }) }).catch(load);
  }
  async function remove(t) {
    await api(`/api/tasks/${t.id}`, { method: "DELETE" });
    load();
  }
  async function clearDone() {
    await api("/api/tasks/clear", { method: "POST", body: JSON.stringify({ list }) });
    load();
  }

  const open = items.filter((t) => !t.done);
  const done = items.filter((t) => t.done);

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6">
      <div className="mx-auto max-w-2xl space-y-4">
        <div>
          <h2 className="text-xl font-semibold">{meta.title}</h2>
          <p className="text-sm text-white/50">{meta.hint}</p>
        </div>
        <div className="flex gap-2">
          <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} placeholder={meta.placeholder}
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-[#141821] px-3 py-2 outline-none focus:border-indigo-400" />
          <button onClick={add} className="rounded-lg bg-indigo-500 px-4 text-sm font-medium hover:bg-indigo-400">Adicionar</button>
        </div>
        {open.length === 0 && done.length === 0 && <p className="py-8 text-center text-white/40">{meta.empty}</p>}
        <ul className="space-y-2">
          {[...open, ...done].map((t) => (
            <li key={t.id} className="flex items-center gap-3 rounded-xl border border-white/10 bg-[#141821] p-3">
              <button onClick={() => toggle(t)} className={`h-5 w-5 shrink-0 rounded border text-[10px] ${t.done ? "border-emerald-400/60 bg-emerald-400/30" : "border-white/30"}`}>{t.done ? "✓" : ""}</button>
              <span className={`min-w-0 flex-1 break-words ${t.done ? "text-white/40 line-through" : ""}`}>{t.title}</span>
              <button onClick={() => remove(t)} className="text-sm text-white/40 hover:text-red-400">✕</button>
            </li>
          ))}
        </ul>
        {done.length > 0 && (
          <button onClick={clearDone} className="text-sm text-white/50 hover:text-white">Limpar concluídas ({done.length})</button>
        )}
      </div>
    </div>
  );
}
