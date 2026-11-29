# ALX-IA

IA pessoal multi-língua (PT-Angola, PT-BR, EN, FR, ES) com chat em streaming, memória de longo prazo e pesquisa web em tempo real.

**Stack:** FastAPI + Groq (llama-3.3-70b-versatile) · Supabase (Postgres, Auth, Storage, RLS) · Tavily · React + Vite + Tailwind · Render.

## Estado

- [x] Fase 1: Auth, chat com histórico, streaming, memória (auto-extração + página de memórias), língua automática + seletor
- [x] Fase 2 (parcial): pesquisa web com Tavily e fontes
- [ ] Fase 2: upload de imagem (Hugging Face)
- [ ] Fase 3: voz, lembretes, tarefas
- [ ] Fase 4: polimento mobile + PWA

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

## Segurança

- RLS activo em todas as tabelas; o backend valida o JWT do Supabase em cada pedido.
- `ALLOWED_EMAILS` (opcional, separado por vírgulas) restringe quem pode usar a app.
- Depois de criares a tua conta, desactiva *Sign ups* no Supabase (Authentication → Providers → Email).
- Nunca faças commit de chaves; usa variáveis de ambiente.
