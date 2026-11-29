import { useEffect, useState } from "react";
import { api } from "../lib/api";

const KINDS = { preference: "Preferência", fact: "Facto", date: "Data", person: "Pessoa", other: "Outro" };

export default function MemoriesPage() {
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [kind, setKind] = useState("fact");
  const [editing, setEditing] = useState(null);

  const load = () => api("/api/memories").then(setItems).catch(console.error);
  useEffect(() => { load(); }, []);

  async function add() {
    if (!text.trim()) return;
    await api("/api/memories", { method: "POST", body: JSON.stringify({ content: text, kind }) });
    setText("");
    load();
  }
  async function save(m) {
    await api(`/api/memories/${m.id}`, { method: "PATCH", body: JSON.stringify({ content: editing.content, kind: m.kind }) });
    setEditing(null);
    load();
  }
  async function remove(m) {
    await api(`/api/memories/${m.id}`, { method: "DELETE" });
    load();
  }

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6">
      <div className="mx-auto max-w-2xl space-y-4">
        <div>
          <h2 className="text-xl font-semibold">Memórias</h2>
          <p className="text-sm text-white/50">O que o ALX-IA sabe sobre ti. É guardado automaticamente quando dizes algo importante; podes editar ou apagar.</p>
        </div>
        <div className="flex gap-2">
          <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded-lg border border-white/10 bg-[#141821] px-2 text-sm">
            {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} placeholder="Adicionar memória…"
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-[#141821] px-3 py-2 outline-none focus:border-indigo-400" />
          <button onClick={add} className="rounded-lg bg-indigo-500 px-4 text-sm font-medium hover:bg-indigo-400">Adicionar</button>
        </div>
        {items.length === 0 && <p className="py-8 text-center text-white/40">Ainda sem memórias.</p>}
        <ul className="space-y-2">
          {items.map((m) => (
            <li key={m.id} className="rounded-xl border border-white/10 bg-[#141821] p-3">
              <div className="mb-1 text-xs text-white/40">{KINDS[m.kind] || m.kind}</div>
              {editing?.id === m.id ? (
                <div className="flex gap-2">
                  <input autoFocus value={editing.content} onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                    className="min-w-0 flex-1 rounded border border-white/10 bg-[#0b0d12] px-2 py-1" />
                  <button onClick={() => save(m)} className="text-sm text-indigo-300">Guardar</button>
                  <button onClick={() => setEditing(null)} className="text-sm text-white/50">Cancelar</button>
                </div>
              ) : (
                <div className="flex items-start gap-3">
                  <p className="flex-1">{m.content}</p>
                  <button onClick={() => setEditing({ id: m.id, content: m.content })} className="text-sm text-white/40 hover:text-white">Editar</button>
                  <button onClick={() => remove(m)} className="text-sm text-white/40 hover:text-red-400">Apagar</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
