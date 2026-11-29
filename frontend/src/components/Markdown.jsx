import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

function Pre({ children }) {
  const [copied, setCopied] = useState(false);
  const text = String(children?.props?.children ?? "").replace(/\n$/, "");
  return (
    <div className="relative">
      <button
        onClick={() => { navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
        className="absolute right-2 top-2 rounded bg-white/10 px-2 py-0.5 text-xs hover:bg-white/20"
      >
        {copied ? "Copiado" : "Copiar"}
      </button>
      <pre>{children}</pre>
    </div>
  );
}

export default function Markdown({ children }) {
  return (
    <div className="prose prose-invert max-w-none prose-pre:bg-[#0b0d12] prose-pre:border prose-pre:border-white/10 prose-p:leading-relaxed">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: Pre, a: (p) => <a {...p} target="_blank" rel="noreferrer" /> }}>
        {children}
      </ReactMarkdown>
    </div>
  );
}
