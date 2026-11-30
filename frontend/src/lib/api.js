import { supabase } from "./supabase";

const API = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function token() {
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token;
}

async function authHeaders() {
  return { "Content-Type": "application/json", Authorization: `Bearer ${await token()}` };
}

export async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    ...opts,
    headers: { ...(await authHeaders()), ...(opts.headers || {}) },
  });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.status === 204 ? null : res.json();
}

// Ficheiro gerado por um job do ambiente de execução (o repositório é privado: passa pela API).
export async function fetchJobFile(jobId, path) {
  const res = await fetch(`${API}/api/jobs/${jobId}/file?path=${encodeURIComponent(path)}`, {
    headers: { Authorization: `Bearer ${await token()}` },
  });
  if (!res.ok) throw new Error("Ficheiro indisponível");
  return res.blob();
}

// Envia áudio (gravado ou ficheiro) para transcrição. Devolve { text }.
export async function uploadAudio(blob, filename, language) {
  const fd = new FormData();
  fd.append("file", blob, filename);
  if (language) fd.append("language", language);
  const res = await fetch(API + "/api/transcribe", {
    method: "POST",
    headers: { Authorization: `Bearer ${await token()}` },
    body: fd,
  });
  if (!res.ok) throw new Error((await res.text()) || "Erro na transcrição");
  return res.json();
}

// Lê o stream SSE do /api/chat e chama onEvent para cada evento.
export async function streamChat(body, onEvent, signal) {
  const res = await fetch(API + "/api/chat", {
    method: "POST",
    headers: await authHeaders(),
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new Error((await res.text()) || "Erro no chat");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop();
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      try {
        const ev = JSON.parse(line.slice(6));
        onEvent(ev);
        if (ev.type === "done") {
          reader.cancel().catch(() => {});
          return;
        }
      } catch {
        /* ignora linha inválida */
      }
    }
  }
}
