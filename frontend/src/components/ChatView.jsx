import { useEffect, useRef, useState } from "react";
import { api, streamChat } from "../lib/api";
import Markdown from "./Markdown.jsx";

// Redimensiona no browser (máx. 1280px, JPEG) para enviar rápido e poupar dados.
function fileToDataUrl(file, max = 1280) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = () => {
      const s = Math.min(1, max / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * s);
      c.height = Math.round(img.height * s);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      resolve(c.toDataURL("image/jpeg", 0.85));
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("Imagem inválida")); };
    img.src = url;
  });
}

function Sources({ sources }) {
  if (!sources?.length) return null;
  return (
    <div className="mt-3 flex flex-wrap gap-2 border-t border-white/10 pt-2 text-xs">
      <span className="text-white/40">Fontes:</span>
      {sources.map((s, i) => (
        <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="max-w-[14rem] truncate rounded bg-white/5 px-2 py-0.5 text-indigo-300 hover:bg-white/10">
          [{i + 1}] {s.title || s.url}
        </a>
      ))}
    </div>
  );
}

export default function ChatView({ conversationId, language, onCreated, onChanged }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [image, setImage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const skipLoad = useRef(false);
  const bottom = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    if (skipLoad.current) { skipLoad.current = false; return; }
    if (!conversationId) { setMessages([]); return; }
    api(`/api/conversations/${conversationId}/messages`).then(setMessages).catch(console.error);
  }, [conversationId]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, status]);

  async function pickImage(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try { setImage(await fileToDataUrl(file)); } catch { alert("Não consegui abrir essa imagem."); }
  }

  async function send() {
    const text = input.trim();
    if ((!text && !image) || busy) return;
    const img = image;
    setInput("");
    setImage(null);
    setBusy(true);
    setStatus("");
    setMessages((m) => [...m, { role: "user", content: text, image_url: img }, { role: "assistant", content: "", sources: [] }]);
    const patchLast = (fn) => setMessages((m) => { const c = [...m]; c[c.length - 1] = fn(c[c.length - 1]); return c; });

    try {
      await streamChat({ conversation_id: conversationId, message: text, language, image: img }, (ev) => {
        if (ev.type === "start" && !conversationId) { skipLoad.current = true; onCreated(ev.conversation_id); }
        if (ev.type === "status") setStatus(ev.text);
        if (ev.type === "sources") patchLast((x) => ({ ...x, sources: ev.sources }));
        if (ev.type === "delta") { setStatus(""); patchLast((x) => ({ ...x, content: x.content + ev.text })); }
        if (ev.type === "error") patchLast((x) => ({ ...x, content: x.content || `⚠️ ${ev.text}` }));
      });
    } catch (e) {
      console.error(e);
      patchLast((x) => ({ ...x, content: x.content || "⚠️ Não foi possível obter resposta." }));
    } finally {
      setBusy(false);
      setStatus("");
      onChanged();
    }
  }

  return (
    <>
      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-6">
          {messages.length === 0 && (
            <div className="pt-24 text-center text-white/40">
              <div className="text-3xl font-semibold text-white/80">Olá 👋</div>
              <p className="mt-2">Pergunta-me qualquer coisa ou envia uma imagem.</p>
            </div>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="flex justify-end">
                <div className="max-w-[85%] space-y-2 rounded-2xl bg-indigo-500/90 px-4 py-2.5">
                  {m.image_url && <img src={m.image_url} alt="anexo" className="max-h-64 rounded-lg" />}
                  {m.content && <div className="whitespace-pre-wrap">{m.content}</div>}
                </div>
              </div>
            ) : (
              <div key={i} className="group">
                {m.content ? <Markdown>{m.content}</Markdown> : <span className="text-white/40">{status || "A pensar…"}</span>}
                <Sources sources={m.sources} />
                {m.content && (
                  <button onClick={() => navigator.clipboard.writeText(m.content)} className="mt-1 text-xs text-white/30 hover:text-white">Copiar resposta</button>
                )}
              </div>
            )
          )}
          <div ref={bottom} />
        </div>
      </div>
      <div className="border-t border-white/10 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <div className="mx-auto max-w-3xl">
          {image && (
            <div className="relative mb-2 inline-block">
              <img src={image} alt="pré-visualização" className="h-20 rounded-lg border border-white/10" />
              <button onClick={() => setImage(null)} className="absolute -right-2 -top-2 h-6 w-6 rounded-full bg-black text-xs">✕</button>
            </div>
          )}
          <div className="flex items-end gap-2">
            <input ref={fileRef} type="file" accept="image/*" onChange={pickImage} className="hidden" />
            <button onClick={() => fileRef.current?.click()} disabled={busy} title="Anexar imagem" className="h-[44px] rounded-xl bg-white/10 px-3 hover:bg-white/20 disabled:opacity-40">📎</button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              rows={1}
              placeholder={image ? "Pergunta algo sobre a imagem (opcional)…" : "Escreve uma mensagem…"}
              className="max-h-40 min-h-[44px] flex-1 resize-none rounded-xl border border-white/10 bg-[#141821] px-3 py-2.5 outline-none focus:border-indigo-400"
            />
            <button onClick={send} disabled={busy || (!input.trim() && !image)} className="h-[44px] rounded-xl bg-indigo-500 px-4 font-medium hover:bg-indigo-400 disabled:opacity-40">
              Enviar
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
