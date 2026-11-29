# ALX-IA

IA pessoal multi-língua (PT-Angola, PT-BR, EN, FR, ES) com chat em streaming, memória de longo prazo, pesquisa web, visão, voz, lembretes e tarefas.

**Stack:** FastAPI + Groq (`openai/gpt-oss-120b`, visão com `qwen/qwen3.8-27b`, Whisper para voz) · Supabase (Postgres, Auth, Storage, RLS) · Tavily · React + Vite + Tailwind · Render.

## Estado

- [x] Fase 1: Auth, chat com histórico, streaming, memória (auto-extração + página), língua automática + seletor
- [x] Fase 2: pesquisa web (Tavily) com fontes; upload de imagem (descrição, OCR)
- [x] Fase 3: voz (gravar/carregar áudio → Whisper; «Ouvir» com a voz do navegador), lembretes, tarefas, lista de compras, resumo de PDF; a IA cria lembretes/tarefas/compras a partir do chat
- [ ] Fase 4: polimento mobile + PWA (avisos de lembrete em segundo plano)

## Correr localmente

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env   # preenche as chaves
uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env      # preenche VITE_*
npm run dev
```

Abre http://localhost:5173.

## Deploy (Render)

O `render.yaml` na raiz define o backend (Web Service Python) e o frontend (Static Site). No Render, cria um Blueprint a partir deste repo e preenche as variáveis marcadas como `sync: false`.

## Notas

- Os modelos do Groq mudam: se um deixar de existir, define `GROQ_MODEL`, `GROQ_FAST_MODEL`, `GROQ_VISION_MODEL` ou `GROQ_STT_MODEL` no Render sem mexer no código.
- O Hugging Face só é usado como reserva para visão e precisa de créditos nos Inference Providers.
- Os avisos de lembrete só aparecem com a app aberta (a Fase 4 traz notificações em segundo plano).

## Segurança

- RLS activo em todas as tabelas; o backend valida o JWT do Supabase em cada pedido.
- `ALLOWED_EMAILS` (opcional, separado por vírgulas) restringe quem pode usar a app.
- Depois de criares a tua conta, desactiva *Sign ups* no Supabase (Authentication → Providers → Email).
- Nunca faças commit de chaves; usa variáveis de ambiente.
