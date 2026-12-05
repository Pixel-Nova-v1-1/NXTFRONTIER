# Nova Study

**Learn Smarter. Adapt Faster.**

Nova Study is an Adaptive AI Learning Assistant that helps students organize course materials, study with a grounded AI Tutor, generate material-based quizzes, uncover knowledge gaps and prerequisite weaknesses, and follow a personalized learning path.

---

## Main Features

- **Subject & Concept Organization:** Create subjects, define or auto-extract concepts, and model prerequisite relationships (e.g., *Algebra → Quadratic Equations*).
- **Study Material Ingestion:** Upload **PDF**, **PPTX**, **DOCX**, **TXT**, **Markdown**, and **Images** (via local offline OCR). Preserves exact page and slide numbers on every indexed chunk.
- **Google Classroom Integration:** Connect with Google OAuth, browse active courses and assignments, and import assignment briefs plus attached Google Docs/PDFs into the searchable study library.
- **Grounded AI Tutor (Central Orchestrator):** Answers questions strictly from uploaded study materials using hybrid retrieval (SQLite FTS5 BM25 + NumPy cosine similarity), inline page/slide citations, adjustable explanation depth (`Simple`, `Standard`, `Detailed`), suggested follow-ups, and a concise tool-activity timeline across 10 controlled learning tools.
- **Adaptive Assessments:** Batched quiz generation (`Multiple Choice`, `True/False`, `Short Answer`) with question deduplication, deterministic Python scoring for objective items, selective Gemini grading for descriptive answers, and source-linked explanations.
- **Mastery & Knowledge-Gap Detection:** Evidence-weighted multi-attempt mastery calculation, recurring misconception tracking, weak-prerequisite gating, and prioritized learning recommendations with clear explanations.

---

## Technology Stack

- **Frontend:** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query 5, Zustand 5, Radix UI, KaTeX + React Markdown.
- **Backend:** Python 3.11–3.12, FastAPI, Uvicorn, Pydantic v2, Loguru.
- **Persistence & Search:** Async SQLite (`aiosqlite` in WAL mode) + SQLite FTS5 BM25 + NumPy cosine similarity.
- **Document Extraction:** `pypdf`, `python-pptx`, `python-docx`, `Pillow` (optional `rapidocr-onnxruntime` for offline image OCR).
- **AI Intelligence Router:** Multi-provider model routing across **Google Gemini**, **GroqCloud**, and **NVIDIA NIM** with empirical task matching, circuit breakers, exponential backoff with jitter, response caching, request deduplication, prompt-injection sanitization, and per-provider usage telemetry.

---

## Installation

### Prerequisites

- **Python** `>=3.11, <3.13`
- **Node.js** `>=22.12.0` and `npm`
- A free-tier **Google Gemini API key** from Google AI Studio

### 1. Backend Setup

```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -e .

# Optional: enable offline OCR for image uploads
pip install -e ".[ocr]"
```

### 2. Frontend Setup

```bash
cd frontend
npm install
```

---

## Environment Setup

Copy `.env.example` to `.env` in the repository root:

```bash
cp .env.example .env
```

Configure the key settings in `.env`:

| Variable | Description | Default |
|---|---|---|
| `GEMINI_API_KEY` | Backend Google Gemini API key | *(optional if Groq/NVIDIA set)* |
| `GEMINI_MODEL` | Gemini generation model | `gemini-2.5-flash` |
| `GEMINI_EMBEDDING_MODEL` | Gemini embedding model (3072-dim) | `gemini-embedding-001` |
| `GROQ_API_KEY` | Backend GroqCloud API key | *(optional if Gemini/NVIDIA set)* |
| `GROQ_MODEL` / `GROQ_REASONING_MODEL` | Groq fast & deep-reasoning models | `qwen/qwen3.8-27b` / `openai/gpt-oss-120b` |
| `NVIDIA_API_KEY` | Backend NVIDIA NIM API key | *(optional if Gemini/Groq set)* |
| `NVIDIA_MODEL` / `NVIDIA_REASONING_MODEL` | NVIDIA NIM fast & deep-reasoning models | `nvidia/nemotron-3.5-bolt-e4b` / `nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `NVIDIA_EMBEDDING_MODEL` | NVIDIA NIM fallback embedding model (2048-dim) | `nvidia/nemotron-3.5-embed-1b` |
| `AI_PRIMARY_PROVIDER` | Primary routing preference (`auto`, `gemini`, `groq`, `nvidia`) | `auto` |
| `AI_FALLBACK_ENABLED` | Automatic schema-preserving cross-provider fallback | `true` |
| `NOVA_STUDY_DATA_DIR` | Directory for uploads and local caches | `./data` |
| `DATABASE_PATH` | SQLite database file location | `./data/nova_study.db` |
| `NOVA_STUDY_PASSWORD` | Optional bearer password for UI & API | *(empty = authentication disabled)* |
| `NOVA_STUDY_MAX_UPLOAD_SIZE_MB` | Maximum upload body size in MB | `50` |
| `API_HOST` / `API_PORT` | FastAPI bind host and port | `127.0.0.1` / `5055` |
| `INTERNAL_API_URL` | Upstream FastAPI URL for Next.js `/api/*` proxy | `http://127.0.0.1:5055` |
| `YOUTUBE_API_KEY` | Backend-only Google API key with YouTube Data API v3 enabled; used for dashboard video recommendations | *(required for dashboard videos)* |
| `GOOGLE_CLASSROOM_CLIENT_ID` / `GOOGLE_CLASSROOM_CLIENT_SECRET` | Google OAuth web application credentials (backend only) | *(unset = Classroom disabled)* |
| `GOOGLE_CLASSROOM_REDIRECT_URI` | OAuth callback URL registered with Google; defaults to Render's `RENDER_EXTERNAL_URL` when available | `http://localhost:5055/api/classroom/oauth/callback` locally |
| `GOOGLE_CLASSROOM_FRONTEND_URL` | Frontend origin used after Google authorization | `http://localhost:3000` |

### Google Classroom Setup

1. In [Google Cloud Console](https://console.cloud.google.com/), create/select a project and enable both the **Google Classroom API** and **Google Drive API**.
2. Configure the OAuth consent screen and declare `classroom.courses.readonly`, `classroom.coursework.me.readonly`, and `drive.readonly`. While testing, add your Google account as a test user.
3. Create an OAuth client ID with application type **Web application**. For local development, add this authorized redirect URI:
   `http://localhost:5055/api/classroom/oauth/callback`
   For Render, add the deployed API callback instead, for example:
   `https://nova-study-api.onrender.com/api/classroom/oauth/callback`
   The callback sent to Google must exactly match an authorized redirect URI.
4. Put the client ID and secret in the backend environment as `GOOGLE_CLASSROOM_CLIENT_ID` and `GOOGLE_CLASSROOM_CLIENT_SECRET`. In Render, set `GOOGLE_CLASSROOM_FRONTEND_URL` to the deployed frontend URL (for example, `https://nova-study-frontend.vercel.app`) so successful authorization returns to the live app. Set `GOOGLE_CLASSROOM_REDIRECT_URI` to the exact Render callback registered with Google, or leave it unset to use Render's `RENDER_EXTERNAL_URL`. For local development, keep the localhost defaults.
5. In Nova Study, open **Google Classroom** and connect your Google account. Google will let you choose the account that has your Classroom courses; it does not need to match your Nova Study login email. If you had already connected Classroom before enabling Drive imports, choose **Change Google account / update permissions** to select the account and consent to the additional scope.

The integration requests read-only access to courses, the signed-in student's coursework, and Google Drive. Google Drive's `drive.readonly` scope technically permits reading all files in that user's Drive; Nova Study only requests files attached to the selected Classroom coursework and imports Google Docs and PDFs. Other attachments remain links in the assignment brief. The imported notes and files are searchable through Nova Study. The integration does not submit work or change grades. Google classifies `drive.readonly` as a restricted scope; public deployment may require OAuth verification and a security assessment. See Google's [Drive scope guidance](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).

### YouTube Video Recommendations

Enable the **YouTube Data API v3** in Google Cloud Console, create an API key restricted to that API, and set it as `YOUTUBE_API_KEY` in the backend environment. The dashboard uses saved mind-map node labels when available. Otherwise, it temporarily extracts topics from study materials using the configured AI provider or a deterministic fallback; this does not save a mind map. Topic labels, material titles, subject names, and extracted section headings are used to find embeddable videos and play them inline. Full document text is not sent to YouTube. Keep the key on the backend; do not add it to frontend environment variables.

---

## Local Development

Run the FastAPI backend (automatically applies SQLite migrations on startup):

```bash
python run_api.py
```

- API root: `http://127.0.0.1:5055`
- Interactive OpenAPI docs: `http://127.0.0.1:5055/docs`

In a second terminal, start the Next.js frontend:

```bash
cd frontend
npm run dev
```

- Web UI: `http://localhost:3000`

### Testing, Linting & Type Checking

```bash
# Backend checks
ruff check api nova_study tests
mypy api nova_study
pytest -v

# Frontend checks
cd frontend
npm run lint
npm run test
npm run build
```

---

## Deployment

### Option 1: Docker / Docker Compose (Single Container)

Nova Study packages both the FastAPI backend (port `5055`) and Next.js standalone server (port `8502`) into a single lightweight container backed by SQLite:

```bash
docker compose up --build -d
```

Or directly via `docker build`:

```bash
docker build -t nova-study .
docker run -p 8502:8502 -p 5055:5055 \
  -e GEMINI_API_KEY="your-gemini-api-key" \
  -v $(pwd)/data:/app/data \
  nova-study
```

Open `http://localhost:8502`.

### Option 2: Free-Tier Cloud Platforms (Render, Hugging Face Spaces, Railway, Fly.io)

1. Deploy using the root `Dockerfile`.
2. Set `GEMINI_API_KEY` (and optional `NOVA_STUDY_PASSWORD`) as environment secrets on the platform.
3. Expose port `8502` for the web application (Next.js automatically proxies `/api/*` requests to FastAPI on `127.0.0.1:5055` inside the container).
4. Attach a persistent volume at `/app/data` when supported by your host so SQLite data and uploaded files persist across restarts.
