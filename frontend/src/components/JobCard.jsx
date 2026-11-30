import { useEffect, useState } from "react";
import { fetchJobFile } from "../lib/api";

const fmtSize = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function Media({ job, file }) {
  const [url, setUrl] = useState(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    let u;
    let alive = true;
    fetchJobFile(job.id, file.path)
      .then((b) => { if (alive) { u = URL.createObjectURL(b); setUrl(u); } })
      .catch(() => alive && setErr(true));
    return () => { alive = false; if (u) URL.revokeObjectURL(u); };
  }, [job.id, file.path]);
  if (err) return null;
  if (!url) return <div className="h-24 w-40 animate-pulse rounded-lg bg-white/5" />;
  return file.kind === "video"
    ? <video src={url} controls className="max-h-72 max-w-full rounded-lg" />
    : <img src={url} alt={file.name} className="max-h-72 max-w-full rounded-lg" />;
}

async function download(job, file) {
  try {
    const blob = await fetchJobFile(job.id, file.path);
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = file.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  } catch {
    alert("Não consegui descarregar o ficheiro.");
  }
}

export default function JobCard({ job }) {
  if (!job) return null;
  const ok = job.status === "success";
  const media = (job.files || []).filter((f) => f.kind === "image" || f.kind === "video").slice(0, 6);
  return (
    <div className="mb-3 space-y-3 rounded-xl border border-white/10 bg-[#141821] p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>⚙️</span>
        <span className="min-w-0 flex-1 truncate font-medium">{job.title}</span>
        <span className={ok ? "text-emerald-300" : "text-amber-300"}>
          {ok ? "✅ concluído" : job.status === "timeout" ? "⏱ tempo esgotado" : "❌ falhou"}
          {job.attempts > 1 ? ` · ${job.attempts} tentativas` : ""}
        </span>
        {job.run_url && <a href={job.run_url} target="_blank" rel="noreferrer" className="text-xs text-indigo-300 hover:underline">ver execução</a>}
      </div>
      {media.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {media.map((f) => <Media key={f.path} job={job} file={f} />)}
        </div>
      )}
      {job.files?.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {job.files.map((f) => (
            <button key={f.path} onClick={() => download(job, f)} className="max-w-full truncate rounded-lg bg-white/5 px-3 py-1.5 text-xs hover:bg-white/10" title={f.path}>
              ⬇ {f.name} <span className="text-white/40">({fmtSize(f.size)})</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
