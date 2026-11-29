import { useEffect, useState } from "react";
import { supabase } from "./lib/supabase";
import { api } from "./lib/api";
import Login from "./components/Login.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ChatView from "./components/ChatView.jsx";
import MemoriesPage from "./components/MemoriesPage.jsx";

export const LANGS = [
  ["pt-AO", "PT-Angola"],
  ["pt-BR", "PT-Brasil"],
  ["en", "English"],
  ["fr", "Français"],
  ["es", "Español"],
];

export default function App() {
  const [session, setSession] = useState(null);
  const [ready, setReady] = useState(false);
  const [convs, setConvs] = useState([]);
  const [active, setActive] = useState(null);
  const [view, setView] = useState("chat");
  const [lang, setLang] = useState("pt-AO");
  const [menu, setMenu] = useState(false);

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
        onMemories={() => { setView("memories"); setMenu(false); }}
        onChanged={loadConvs}
        onDeleted={(id) => { if (id === active) setActive(null); loadConvs(); }}
        email={session.user.email}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-white/10 px-4 py-3">
          <button className="md:hidden rounded-lg bg-white/10 px-3 py-1.5 text-sm" onClick={() => setMenu(true)}>☰</button>
          <h1 className="font-semibold tracking-tight">ALX-IA</h1>
          <select
            value={lang}
            onChange={(e) => changeLang(e.target.value)}
            className="ml-auto rounded-lg border border-white/10 bg-[#141821] px-2 py-1.5 text-sm"
            title="Língua preferida (a IA responde na língua que escreveres)"
          >
            {LANGS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
          </select>
        </header>
        {view === "memories" ? (
          <MemoriesPage />
        ) : (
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
