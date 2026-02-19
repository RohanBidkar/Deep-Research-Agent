# Deep Research Agent

React + TypeScript frontend and FastAPI backend using LangChain + Groq for deep research, report generation, and PDF export.

## Stack

- Frontend: React, TypeScript, Vite
- Backend: FastAPI
- Agent: LangChain + LangGraph ReAct agent
- LLM: Groq (`langchain-groq`)
- PDF: ReportLab

## Project Structure

- `src/`: React UI
- `backend/app/main.py`: FastAPI app entrypoint
- `backend/app/services/deep_research.py`: research workflow
- `backend/app/services/pdf_generator.py`: PDF generator
- `backend/app/api/routes.py`: API endpoints

## Environment Variables

Frontend (`.env`):

```bash
VITE_API_BASE_URL=http://localhost:8000
```

Backend (`backend/.env`):

```bash
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_MAX_TOKENS=1200
TAVILY_API_KEY=your_tavily_api_key_here
CORS_ALLOW_ORIGINS=http://localhost:5173
```

## Run Locally

1. Install frontend deps:

```bash
npm install
```

2. Install backend deps:

```bash
python -m venv .venv
.venv\\Scripts\\activate
pip install -r backend/requirements.txt
```

3. Start backend:

```bash
uvicorn app.main:app --reload --app-dir backend
```

4. Start frontend:

```bash
npm run dev
```

Frontend runs on `http://localhost:5173` and backend on `http://localhost:8000`.

## API Endpoints

- `POST /api/research`: runs the deep research agent and returns markdown report + sources
- `POST /api/research/stream`: streams progress updates (`progress`, `done`, `error`) while researching
- `POST /api/research/pdf`: returns a generated PDF from report markdown
- `GET /health`: health check

## Deploy on Render (Single Web Service with Docker)

This repo includes a root `Dockerfile` that:
- builds the React frontend (`npm run build`)
- serves FastAPI + static frontend from one container

### Render setup

1. Push this project to GitHub.
2. In Render, create a new **Web Service**.
3. Select your repo.
4. Set **Environment** to `Docker`.
5. Add env vars in Render:
   - `GROQ_API_KEY`
   - `TAVILY_API_KEY`
   - `GROQ_MODEL` (optional, default in app)
   - `GROQ_MAX_TOKENS` (optional, default in app)
   - `CORS_ALLOW_ORIGINS` (set to your Render URL, for example `https://your-app.onrender.com`)
6. Deploy.

The app will be available from one URL:
- Frontend: `/`
- API: `/api/*`
- Health: `/health`
