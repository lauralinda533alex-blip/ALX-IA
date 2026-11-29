import { useEffect, useRef, useState } from "react";
import { supabase } from "./lib/supabase";
import { api } from "./lib/api";
import Login from "./components/Login.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ChatView from "./components/ChatView.jsx";
import MemoriesPage from "./components/MemoriesPage.jsx";
import RemindersPage from "./components/RemindersPage.jsx";
import TasksPage from "./components/TasksPage.jsx";

export const LANGS = [
  ["pt-AO", "PT-Angola"],
  ["pt-BR", "PT-Brasil"],
  ["en", "English"],
  ["fr", "Français"],
  ["es", "Español"],
];

function beep() {
  try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    const o = ac.createOscillator();
    const g = ac.createGain();
    o.connect(g);
    g.connect(ac.destination);
    o.frequency.value = 880;
    g.gain.value = 0.1;
    o.start();
    setTimeout(() => { o.stop(); ac.close(); }, 500);
  } catch { /* sem áudio */ }
}

export default function App() {
  const [session, setSession] = useState(null);
  const [ready, setReady] = useState(false);
  const [convs, setConvs] = useState([]);
  const [active, setActive] = useState(null);
  const [view, setView] = useState("chat");
  const [lang, setLang] = useState("pt-AO");
  const [menu, setMenu] = useState(false);
  const [alerts, setAlerts] = useState([]);
  const fired = useRef(new Set());

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setReady(true);
    });
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => setSession(s));
    return () => sub.subscription.unsubscribe();
  }, []);

  const loadConvs = async () => setConvs(await api("/api/conversations"));

  useEffect(() => {
    if (!session) return;
    loadConvs().catch(console.error);
    api("/api/profile")
      .then((p) => p?.language && setLang(p.language))
      .catch(console.error);
  }, [session?.user?.id]);

  // Avisos de lembretes (com a app aberta): verifica de 30 em 30 segundos.
  useEffect(() => {
    if (!session) return;
    const check = async () => {
      try {
        const list = await api("/api/reminders?pending=true");
        const now = Date.now();
        for (const r of list) {
          if (new Date(r.remind_at).getTime() <= now && !fired.current.has(r.id)) {
            fired.current.add(r.id);
            setAlerts((a) => [...a, r]);
            beep();
            navigator.vibrate?.(300);
            try {
              if (typeof Notification !== "undefined" && Notification.permission === "granted") new Notification("⏰ Lembrete", { body: r.title });
            } catch { /* alguns telemóveis não permitem */ }
            api(`/api/reminders/${r.id}`, { method: "PATCH", body: JSON.stringify({ done: true }) }).catch(() => {});
          }
        }
      } catch { /* sem rede / API a acordar */ }
    };
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, [session?.user?.id]);

  const changeLang = (l) => {
    setLang(l);
    api("/api/profile", { method: "PATCH", body: JSON.stringify({ language: l }) }).catch(console.error);
  };

  if (!ready) return null;
  if (!session) return <Login />;

  return (
    <div className="flex h-full">
      <Sidebar
        open={menu}
        onClose={() => setMenu(false)}
        convs={convs}
        active={active}
        view={view}
        onNew={() => { setActive(null); setView("chat"); setMenu(false); }}
        onSelect={(id) => { setActive(id); setView("chat"); setMenu(false); }}
        onView={(v) => { setView(v); setMenu(false); }}
        onChanged={loadConvs}
        onDeleted={(id) => { if (id === active) setActive(null); loadConvs(); }}
        email={session.user.email}
      />
      <main className="relative flex min-w-0 flex-1 flex-col">
        {alerts.length > 0 && (
          <div className="absolute inset-x-0 top-0 z-10 space-y-2 p-3">
            {alerts.map((r) => (
              <div key={r.id} className="flex items-center gap-3 rounded-xl border border-amber-400/40 bg-amber-500/90 px-4 py-3 text-black shadow-lg">
                <span className="text-xl">⏰</span>
                <span className="min-w-0 flex-1 break-words font-medium">{r.title}</span>
                <button onClick={() => setAlerts((a) => a.filter((x) => x.id !== r.id))} className="rounded-lg bg-black/20 px-3 py-1 text-sm">OK</button>
              </div>
            ))}
          </div>
        )}
        <header className="flex items-center gap-3 border-b border-white/10 px-4 py-3">
          <button className="md:hidden rounded-lg bg-white/10 px-3 py-1.5 text-sm" onClick={() => setMenu(true)}>☰</button>
          <h1 className="font-semibold tracking-tight">ALX-IA</h1>
          <select
            value={lang}
            onChange={(e) => changeLang(e.target.value)}
            className="ml-auto rounded-lg border border-white/10 bg-[#141821] px-2 py-1.5 text-sm"
            title="Língua preferida (a IA responde na língua que escreveres; a voz usa esta língua)"
          >
            {LANGS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
          </select>
        </header>
        {view === "memories" && <MemoriesPage />}
        {view === "reminders" && <RemindersPage />}
        {view === "tasks" && <TasksPage key="todo" list="todo" />}
        {view === "shopping" && <TasksPage key="shopping" list="shopping" />}
        {view === "chat" && (
          <ChatView
            conversationId={active}
            language={lang}
            onCreated={(id) => setActive(id)}
            onChanged={loadConvs}
          />
        )}
      </main>
    </div>
  );
}
