import { useState } from "react";
import { supabase } from "../lib/supabase";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [signup, setSignup] = useState(false);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    const fn = signup ? supabase.auth.signUp : supabase.auth.signInWithPassword;
    const { data, error } = await fn.call(supabase.auth, { email, password });
    setBusy(false);
    if (error) setMsg(error.message);
    else if (signup && !data.session) setMsg("Conta criada. Confirma o e-mail e depois entra.");
  }

  return (
    <div className="flex h-full items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-white/10 bg-[#141821] p-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">ALX-IA</h1>
          <p className="text-sm text-white/50">A tua IA pessoal</p>
        </div>
        <input type="email" required placeholder="E-mail" value={email} onChange={(e) => setEmail(e.target.value)}
          className="w-full rounded-lg border border-white/10 bg-[#0b0d12] px-3 py-2 outline-none focus:border-indigo-400" />
        <input type="password" required minLength={6} placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)}
          className="w-full rounded-lg border border-white/10 bg-[#0b0d12] px-3 py-2 outline-none focus:border-indigo-400" />
        {msg && <p className="text-sm text-amber-300">{msg}</p>}
        <button disabled={busy} className="w-full rounded-lg bg-indigo-500 py-2 font-medium hover:bg-indigo-400 disabled:opacity-50">
          {busy ? "…" : signup ? "Criar conta" : "Entrar"}
        </button>
        <button type="button" onClick={() => setSignup(!signup)} className="w-full text-sm text-white/50 hover:text-white">
          {signup ? "Já tenho conta" : "Criar conta"}
        </button>
      </form>
    </div>
  );
}
