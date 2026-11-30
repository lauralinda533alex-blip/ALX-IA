import { useEffect, useRef, useState } from "react";
import { api, streamChat, uploadAudio } from "../lib/api";
import Markdown from "./Markdown.jsx";
import JobCard from "./JobCard.jsx";

const TTS_LANG = { "pt-AO": "pt-PT", "pt-BR": "pt-BR", en: "en-US", fr: "fr-FR", es: "es-ES" };
const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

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

function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = reject;
    r.readAsDataURL(file);
  });
}

function cleanForSpeech(t) {
  return t
    .replace(/```[\s\S]*?```/g, " (bloco de código) ")
    .replace(/\[(\d+)\]/g, "")
    .replace(/[*_#>`|~]/g, "")
    .replace(/\s+/g, " ")
    .trim();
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

function Actions({ actions }) {
  if (!actions?.length) return null;
  return (
    <div className="mb-2 flex flex-wrap gap-2">
      {actions.map((a, i) => (
        <span key={i} className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs text-emerald-300">
          {a.type === "reminder" ? `⏰ ${a.title} · ${a.when}` : a.type === "task" ? `✅ ${a.title}` : `🛒 ${a.items.join(", ")}`}
        </span>
      ))}
    </div>
  );
}

export default function ChatView({ conversationId, language, onCreated, onChanged }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [attach, setAttach] = useState(null); // { kind: "image"|"pdf", dataUrl, name? }
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [rec, setRec] = useState(null);
  const [transcribing, setTranscribing] = useState(false);
  const [speaking, setSpeaking] = useState(null);
  const [jobs, setJobs] = useState([]); // trabalhos em segundo plano desta conversa
  const [pollKey, setPollKey] = useState(0);
  const hadJobs = useRef(false);
  const skipLoad = useRef(false);
  const bottom = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    if (skipLoad.current) { skipLoad.current = false; return; }
    if (!conversationId) { setMessages([]); return; }
    api(`/api/conversations/${conversationId}/messages`).then(setMessages).catch(console.error);
  }, [conversationId]);

  // Trabalhos em segundo plano: ao abrir a conversa (e enquanto houver um em curso) vai vendo o estado.
  // Quando termina, recarrega as mensagens: a resposta com os ficheiros já lá está.
  useEffect(() => {
    if (!conversationId) { setJobs([]); hadJobs.current = false; return; }
    let alive = true;
    let timer;
    const tick = async () => {
      let list = [];
      try { list = await api(`/api/conversations/${conversationId}/jobs`); } catch { /* API a acordar */ }
      if (!alive) return;
      setJobs(list);
      if (hadJobs.current && list.length === 0) {
        api(`/api/conversations/${conversationId}/messages`).then((m) => alive && setMessages(m)).catch(console.error);
        onChanged();
      }
      hadJobs.current = list.length > 0;
      if (list.length > 0) timer = setTimeout(tick, 5000);
    };
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [conversationId, pollKey]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, status]);
  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  // ---------- anexos ----------
  async function transcribeBlob(blob, name) {
    setTranscribing(true);
    try {
      const { text } = await uploadAudio(blob, name, language);
      if (text) setInput((p) => (p ? p + " " : "") + text);
      else alert("Não percebi nada no áudio.");
    } catch (e) {
      console.error(e);
      alert("Não consegui transcrever o áudio.");
    } finally {
      setTranscribing(false);
    }
  }

  async function pickFile(e) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    try {
      if (f.type.startsWith("image/")) setAttach({ kind: "image", dataUrl: await fileToDataUrl(f) });
      else if (f.type === "application/pdf") {
        if (f.size > 10 * 1024 * 1024) return alert("PDF demasiado grande (máx. 10 MB).");
        setAttach({ kind: "pdf", name: f.name, dataUrl: await readAsDataUrl(f) });
      } else if (f.type.startsWith("audio/")) {
        if (f.size > 25 * 1024 * 1024) return alert("Áudio demasiado grande (máx. 25 MB).");
        await transcribeBlob(f, f.name);
      } else alert("Formato não suportado. Usa imagem, PDF ou áudio.");
    } catch {
      alert("Não consegui abrir esse ficheiro.");
    }
  }

  // ---------- gravação de voz ----------
  async function toggleRec() {
    if (rec) { rec.stop(); return; }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      return alert("Este navegador não suporta gravação de áudio.");
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks = [];
      mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      mr.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setRec(null);
        const mime = mr.mimeType || "audio/webm";
        const ext = mime.includes("mp4") ? "mp4" : mime.includes("ogg") ? "ogg" : "webm";
        if (chunks.length) transcribeBlob(new Blob(chunks, { type: mime }), `audio.${ext}`);
      };
      mr.start();
      setRec(mr);
    } catch {
      alert("Não consegui aceder ao microfone. Verifica a permissão do navegador.");
    }
  }

  // ---------- resposta em voz (TTS do navegador) ----------
  function speak(i, text) {
    const synth = window.speechSynthesis;
    if (!synth) return alert("Este navegador não suporta voz.");
    synth.cancel();
    if (speaking === i) { setSpeaking(null); return; }
    const u = new SpeechSynthesisUtterance(cleanForSpeech(text));
    u.lang = TTS_LANG[language] || "pt-PT";
    u.onend = u.onerror = () => setSpeaking(null);
    setSpeaking(i);
    synth.speak(u);
  }

  // ---------- enviar ----------
  async function send() {
    const text = input.trim();
    if ((!text && !attach) || busy || transcribing) return;
    const a = attach;
    window.speechSynthesis?.cancel();
    setSpeaking(null);
    setInput("");
    setAttach(null);
    setBusy(true);
    setStatus("");
    setMessages((m) => [
      ...m,
      { role: "user", content: text, image_url: a?.kind === "image" ? a.dataUrl : undefined, file_name: a?.kind === "pdf" ? a.name : undefined },
      { role: "assistant", content: "", sources: [], actions: [] },
    ]);
    const patchLast = (fn) => setMessages((m) => { const c = [...m]; c[c.length - 1] = fn(c[c.length - 1]); return c; });

    try {
      await streamChat(
        {
          conversation_id: conversationId,
          message: text,
          language,
          tz: TZ,
          image: a?.kind === "image" ? a.dataUrl : undefined,
          pdf: a?.kind === "pdf" ? a.dataUrl : undefined,
          pdf_name: a?.kind === "pdf" ? a.name : undefined,
        },
        (ev) => {
          if (ev.type === "start" && !conversationId) { skipLoad.current = true; onCreated(ev.conversation_id); }
          if (ev.type === "status") setStatus(ev.text);
          if (ev.type === "sources") patchLast((x) => ({ ...x, sources: ev.sources }));
          if (ev.type === "actions") patchLast((x) => ({ ...x, actions: ev.actions }));
          if (ev.type === "job_started") setPollKey((k) => k + 1);
          if (ev.type === "delta") { setStatus(""); patchLast((x) => ({ ...x, content: x.content + ev.text })); }
          if (ev.type === "error") patchLast((x) => ({ ...x, content: x.content || `⚠️ ${ev.text}` }));
        }
      );
    } catch (e) {
      console.error(e);
      patchLast((x) => ({ ...x, content: x.content || "⚠️ Não foi possível obter resposta." }));
    } finally {
      setBusy(false);
      setStatus("");
      onChanged();
      setPollKey((k) => k + 1);
    }
  }

  return (
    <>
      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-6">
          {messages.length === 0 && (
            <div className="pt-24 text-center text-white/40">
              <div className="text-3xl font-semibold text-white/80">Olá 👋</div>
              <p className="mt-2">Pergunta-me qualquer coisa, envia uma imagem, um PDF ou fala comigo 🎤</p>
              <p className="mt-1 text-sm">Ex.: «lembra-me amanhã às 9h de ligar ao João» ou «faz um render de um cubo no Blender»</p>
            </div>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="flex justify-end">
                <div className="max-w-[85%] space-y-2 rounded-2xl bg-indigo-500/90 px-4 py-2.5">
                  {m.image_url && <img src={m.image_url} alt="anexo" className="max-h-64 rounded-lg" />}
                  {m.file_name && <div className="rounded-lg bg-black/20 px-3 py-1.5 text-sm">📄 {m.file_name}</div>}
                  {m.content && <div className="whitespace-pre-wrap">{m.content}</div>}
                </div>
              </div>
            ) : (
              <div key={i}>
                <Actions actions={m.actions} />
                <JobCard job={m.job} />
                {m.content ? <Markdown>{m.content}</Markdown> : <span className="text-white/40">{status || "A pensar…"}</span>}
                <Sources sources={m.sources} />
                {m.content && (
                  <div className="mt-1 flex gap-4 text-xs text-white/30">
                    <button onClick={() => navigator.clipboard.writeText(m.content)} className="hover:text-white">Copiar resposta</button>
                    <button onClick={() => speak(i, m.content)} className="hover:text-white">{speaking === i ? "⏹ Parar" : "🔊 Ouvir"}</button>
                  </div>
                )}
              </div>
            )
          )}
          {jobs.length > 0 && (
            <div className="flex items-center gap-3 rounded-xl border border-indigo-400/30 bg-indigo-500/10 px-4 py-3 text-sm">
              <span className="h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-indigo-400" />
              <div className="min-w-0 flex-1">
                <div className="truncate">{jobs[0].status_text || "A trabalhar…"}</div>
                <div className="text-xs text-white/50">Em segundo plano. Podes sair: o resultado aparece nesta conversa.</div>
              </div>
            </div>
          )}
          <div ref={bottom} />
        </div>
      </div>
      <div className="border-t border-white/10 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <div className="mx-auto max-w-3xl">
          {attach && (
            <div className="relative mb-2 inline-block">
              {attach.kind === "image" ? (
                <img src={attach.dataUrl} alt="pré-visualização" className="h-20 rounded-lg border border-white/10" />
              ) : (
                <div className="rounded-lg border border-white/10 bg-[#141821] px-3 py-2 text-sm">📄 {attach.name}</div>
              )}
              <button onClick={() => setAttach(null)} className="absolute -right-2 -top-2 h-6 w-6 rounded-full bg-black text-xs">✕</button>
            </div>
          )}
          {(rec || transcribing) && (
            <div className="mb-2 text-sm text-amber-300">{rec ? "🔴 A gravar… toca no microfone para parar" : "A transcrever o áudio…"}</div>
          )}
          {busy && status && <div className="mb-2 text-sm text-white/50">{status}</div>}
          <div className="flex items-end gap-2">
            <input ref={fileRef} type="file" accept="image/*,application/pdf,audio/*" onChange={pickFile} className="hidden" />
            <button onClick={() => fileRef.current?.click()} disabled={busy || !!rec} title="Anexar imagem, PDF ou áudio" className="h-[44px] rounded-xl bg-white/10 px-3 hover:bg-white/20 disabled:opacity-40">📎</button>
            <button onClick={toggleRec} disabled={busy || transcribing} title="Gravar voz" className={`h-[44px] rounded-xl px-3 disabled:opacity-40 ${rec ? "bg-red-500 hover:bg-red-400" : "bg-white/10 hover:bg-white/20"}`}>{rec ? "⏹" : "🎤"}</button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              rows={1}
              placeholder={attach ? "Pergunta algo sobre o ficheiro (opcional)…" : "Escreve uma mensagem…"}
              className="max-h-40 min-h-[44px] min-w-0 flex-1 resize-none rounded-xl border border-white/10 bg-[#141821] px-3 py-2.5 outline-none focus:border-indigo-400"
            />
            <button onClick={send} disabled={busy || transcribing || !!rec || (!input.trim() && !attach)} className="h-[44px] rounded-xl bg-indigo-500 px-4 font-medium hover:bg-indigo-400 disabled:opacity-40">
              Enviar
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
