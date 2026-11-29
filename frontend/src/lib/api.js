import { supabase } from "./supabase";

const API = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function authHeaders() {
  const { data } = await supabase.auth.getSession();
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${data.session?.access_token}`,
  };
}

export async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    ...opts,
    headers: { ...(await authHeaders()), ...(opts.headers || {}) },
  });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.status === 204 ? null : res.json();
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
