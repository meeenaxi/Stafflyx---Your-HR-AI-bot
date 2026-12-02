# 🤖 Stafflyx — Your HR AI Assistant

**A privacy-first, agentic RAG assistant that answers employee HR questions from company policies *and* each employee's own HR record, running entirely on local models.**

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![FAISS](https://img.shields.io/badge/FAISS-vector%20search-0467DF)
![Ollama](https://img.shields.io/badge/Ollama-local%20LLM-000000)
![Sentence Transformers](https://img.shields.io/badge/Embeddings-all--MiniLM--L6--v2-FFB000)
![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white)

<p align="center">
  <img src="docs/screenshots/employee-chat.png" width="49%" alt="Employee chat">
  <img src="docs/screenshots/admin-dashboard.png" width="49%" alt="Admin dashboard">
</p>

---

## Why Stafflyx?

HR teams answer the same questions every day: *"How many leave days do I have left?"*, *"What's the remote work policy?"*, *"When is my review?"*. Generic chatbots can't answer the personal ones, and sending HR data to a cloud LLM is usually off-limits.

Stafflyx combines **retrieval-augmented generation over HR documents** with **live, per-employee data from MySQL**. Everything (embeddings, vector search and the LLM) runs **on-premises**, so no employee data leaves your infrastructure.

### Key features

- 💬 **Employee chat portal.** Employees log in with ID + PIN and get personalised answers with **source citations**, linked training videos and HR links.
- 🧠 **Five-agent pipeline.** Intent classification, retrieval and reranking, context building, grounded answer generation and source attribution.
- ⚡ **FAQ fast-path.** Common personal questions (leave balance, bonus target, next review) are answered instantly from the employee record without calling the LLM.
- 🤔 **Clarifying questions** when intent confidence is low, and **frustration detection** that escalates to a human HR contact.
- 🔔 **Proactive nudges**, e.g. "your review is in 5 days" or "only 2 leave days left".
- 🗂️ **Admin console.** HR staff upload PDFs, Word files, Markdown, videos, images and links; re-index the knowledge base; browse employees; and see chat analytics and system health, all without code.
- 🛡️ **Graceful degradation.** No Ollama? The assistant returns extractive answers from the documents. No MySQL? Employee data falls back to a JSON file. No internet for the embedding model? A hashed bag-of-words embedder keeps search working.

## Architecture

```mermaid
flowchart TD
    U[Employee question] --> O{Orchestrator}
    O -->|frustration detected| ESC[Escalate to HR contact]
    O --> A1[1 · Query Agent<br/>intent · confidence · FAQ match]
    A1 -->|FAQ hit| FAQ[Personalised answer<br/>from employee record]
    A1 -->|low confidence| CQ[Clarifying question]
    A1 --> A2[2 · Retrieval Agent<br/>FAISS search + keyword rerank]
    A2 --> A3[3 · Context Builder<br/>text · video · link chunks]
    DB[(MySQL<br/>employee data)] --> A4
    A3 --> A4[4 · Answer Agent<br/>Ollama · grounded prompt]
    A4 --> A5[5 · Source Agent<br/>citations + relevance]
    A5 --> R[Answer + sources + follow-ups]

    subgraph Ingestion [Admin: knowledge-base ingestion]
      F[PDF · DOCX · MD · TXT<br/>videos · images · link JSON] --> CH[Hybrid chunker] --> EMB[MiniLM embeddings] --> FAISS[(FAISS index)]
    end
    FAISS --> A2
```

| Agent | Responsibility |
|---|---|
| **Query Agent** | Regex-based intent classification (leave, salary, benefits, performance, policy…), confidence scoring, FAQ cache, and deciding whether personal data is needed |
| **Retrieval Agent** | Cosine search in FAISS (category-aware with fallback), then reranking that blends the semantic score (80%) with keyword overlap (20%) |
| **Context Builder** | Groups chunks by media type and assembles the LLM context |
| **Answer Agent** | Prompts the local Ollama model with the documents, the employee record (PIN excluded) and chat history; falls back to extractive answers if offline |
| **Source Agent** | Deduplicated citations with relevance scores |

All agents run synchronously in a worker thread (`asyncio.to_thread`), so the FastAPI event loop stays responsive.

## Screenshots

| Admin dashboard | Employee management |
|---|---|
| ![](docs/screenshots/admin-dashboard.png) | ![](docs/screenshots/admin-employees.png) |
| **Knowledge base** | **Upload content** |
| ![](docs/screenshots/admin-knowledge-base.png) | ![](docs/screenshots/admin-upload.png) |
| **Personalised answer** | **Policy answer** |
| ![](docs/screenshots/employee-chat.png) | ![](docs/screenshots/employee-chat-policy.png) |

## Quick start

```bash
git clone https://github.com/meeenaxi/Stafflyx---Your-HR-AI-bot.git
cd Stafflyx---Your-HR-AI-bot
pip install -r requirements.txt

python -m scripts.setup_and_seed   # checks deps, seeds MySQL (if available), indexes the knowledge base
python -m scripts.launch_all       # starts both apps
```

| Interface | URL | Demo login |
|---|---|---|
| Employee chat | http://localhost:7861 | `EMP001` / `1234` |
| Admin console | http://localhost:7860 | `admin` / `stafflyx@admin2024` |

That's enough for a working demo. MySQL and Ollama are optional upgrades, described below.

### Optional: enable the local LLM (Ollama)

```bash
# install from https://ollama.com, then:
ollama pull mistral
ollama serve
```
On low-RAM machines use a smaller model, e.g. `OLLAMA_MODEL=phi3:mini`.

### Optional: use MySQL for employee data

```sql
CREATE DATABASE stafflyx_hr;
CREATE USER 'stafflyx_user'@'%' IDENTIFIED WITH mysql_native_password BY 'stafflyx_pass';
GRANT ALL PRIVILEGES ON stafflyx_hr.* TO 'stafflyx_user'@'%';
FLUSH PRIVILEGES;
```
Then re-run `python -m scripts.setup_and_seed` to create the tables and insert the demo employees.

> The user must use `mysql_native_password`. MySQL 8's default `caching_sha2_password` can make the Python connector hang on Windows.

## Demo employees

All data is fictional.

| ID | PIN | Name | Department | Role |
|---|---|---|---|---|
| EMP001 | 1234 | Alice Johnson | Engineering | Senior Software Engineer |
| EMP002 | 5678 | Brian Martinez | Marketing | Marketing Manager |
| EMP003 | 9012 | Carol White | HR | HR Business Partner |
| EMP004 | 3456 | David Chen | Engineering | Engineering Director |
| EMP005 | 7890 | Priya Sharma | Finance | Financial Analyst |

**Try asking:** *"How many days of annual leave do I have left?"*, *"What does the premium health plan cover?"*, *"How does the PIP process work?"*, *"Which onboarding videos are available?"*, *"What is my bonus target?"*

## Configuration

All settings live in `config/settings.py`; the main ones can be overridden with environment variables:

| Variable | Default | Description |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | `mistral` | Model name |
| `MYSQL_HOST` / `MYSQL_PORT` | `127.0.0.1` / `3306` | MySQL server |
| `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DB` | `stafflyx_user` / `stafflyx_pass` / `stafflyx_hr` | Credentials |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | `admin` / `stafflyx@admin2024` | Admin console login. **Change this in any real deployment.** |

Chunking (`CHUNK_SIZE`, `CHUNK_OVERLAP`) and retrieval (`RETRIEVAL_TOP_K`, `RERANK_TOP_N`, `SIMILARITY_THRESHOLD`) are also tunable there.

## Project structure

```
├── backend/
│   ├── agents/            # orchestrator, query agent, employee service, source agent
│   ├── chunking/          # hybrid chunker: PDF, DOCX, Markdown/TXT, video metadata, images, link JSON
│   ├── ingestion/         # indexing pipeline + admin uploads
│   ├── retrieval/         # FAISS search + keyword reranking + grouping
│   ├── vector_db/         # FAISS store (persistence, upsert, delete, stats) + embeddings
│   └── llm/               # Ollama client, grounded prompt, offline fallback
├── config/settings.py     # all configuration
├── frontend/
│   ├── admin_ui/          # admin console (FastAPI, port 7860)
│   └── user_ui/           # employee chat (FastAPI, port 7861)
├── knowledge_base/        # policies · benefits · training · images · links (demo content included)
├── data/employee_data/    # JSON fallback employee records
├── scripts/               # setup_and_seed · launch_all · reindex
└── docs/screenshots/
```

## Managing the knowledge base

Upload files from the admin console, or drop them into `knowledge_base/<category>/` and run:

```bash
python -m scripts.reindex           # incremental
python -m scripts.reindex --reset   # rebuild from scratch
```

| Type | Extensions | How it's chunked |
|---|---|---|
| Documents | `.pdf` `.docx` `.md` `.txt` | Section-aware, sentence-based chunks with overlap |
| Videos | `.mp4` `.avi` `.mov` `.mkv` | Metadata chunk (from `training_videos.json` if present) |
| Images | `.png` `.jpg` `.jpeg` `.gif` `.webp` | Caption chunk from the file name |
| Links | `.json` | One chunk per link entry |

Re-uploading a file replaces its old chunks, so edited policies never leave stale answers behind.

## Troubleshooting

- **MySQL connection hangs.** Recreate the user with `mysql_native_password` (see above).
- **Ollama is slow or times out.** Increase `OLLAMA_TIMEOUT` in `config/settings.py` or use a smaller model.
- **An index error appears after switching embedding models.** Run `python -m scripts.reindex --reset`.
- **The admin console shows MySQL as red.** That's expected without MySQL; the app is using the JSON fallback.

## Roadmap

- Hash PINs and move to proper session tokens / SSO
- LLM-based intent classification and query rewriting
- Cross-encoder reranking and hybrid BM25 + vector search
- Persist chat analytics to the database (currently in memory)
- Vision-model captions for uploaded images

## Tech stack

**FastAPI · Uvicorn · FAISS · sentence-transformers (all-MiniLM-L6-v2) · Ollama (Mistral) · MySQL 8 · pypdf · python-docx · httpx**
