# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

AI成长陪伴 MVP — a web chat app that guides teens through structured multi-round conversation topics. Each topic is a 5-round script where the AI progressively tells a story and prompts reflection. Backend is FastAPI; frontend is a single HTML file with vanilla JS.

## How to run

```bash
# Backend (from backend/)
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

- Runs without any API key — `llm_client.py` auto-falls back to **mock mode** (replays preset scripts from `topics.py`).
- Frontend: open `frontend/index.html` directly in a browser. It talks to `http://127.0.0.1:8000` by default — edit the `API_BASE` const in the `<script>` block if the backend is elsewhere.
- Sessions persist across restarts in `backend/sessions.db` (SQLite). Override the path with `SESSIONS_DB_PATH` in `.env`.

### Switching to a real LLM

Copy `backend/.env.example` to `backend/.env` and fill in `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`. Defaults target DeepSeek; the `.env.example` has comments for switching to Qwen (通义千问). Uses the `openai` SDK so any OpenAI-compatible endpoint works.

### Validating topic content before it goes live

```bash
python validate_topics.py         # batch-scans everything already in topics.py
# or, for a single piece of text not yet committed to topics.py:
curl -X POST http://127.0.0.1:8000/api/admin/moderate -H "Content-Type: application/json" -d '{"text": "..."}'
```

## Architecture

**Multi-round state machine** — the core. A session is keyed by UUID, holding `topic_id` + `round` number + `history`. Each `/api/chat` call advances the round counter by 1 until `total_rounds` is reached. No branching logic; the "state machine" is purely linear round progression.

**Session persistence** (`backend/db.py`) — SQLite-backed, replacing the old in-memory dict. `create_session` / `get_session` / `update_session` mirror the previous dict-based API so `main.py`'s call sites barely changed. Each call opens a short-lived connection; fine for MVP-scale concurrency. History is stored as a JSON-serialized column.

**Topic scripts** (`backend/topics.py`) — a Python dict `TOPICS` where each topic has exactly 5 rounds. Each round defines the AI's reference script (`ai_message`), the emotional trigger, expected user response direction, and key points to communicate. `zhang_xue_ji_che` rounds 3-5 are `[TODO]` placeholders waiting for verified source material.

**LLM layer** (`backend/llm_client.py`) — wraps OpenAI-compatible calls. In mock mode (no `LLM_API_KEY`), `generate_reply()` returns the `reference_script` verbatim with an optional `[mock]` prefix. In live mode, it builds a system prompt from the round's `key_points` + `reference_script` and calls the model. Session `history` is passed as `messages` for conversational continuity. Also exposes `moderate_content()`, a separate chat-completion call used only by `content_moderation.py` to classify whether a piece of topic material is appropriate — fails closed (flags for manual review) if the call errors.

**Anti-topic-drift guardrails** (`backend/guardrails.py`) — defense in depth on top of the system prompt's own "stay on topic" instruction:
- Input side (`detect_injection_attempt`): regex patterns for common jailbreak/instruction-override phrasing (e.g. "忽略之前的设定", "现在你是..."). A hit skips the LLM call entirely and returns a fixed redirect line — also saves an API call.
- Output side (`enforce_on_topic`): after generation, falls back to the round's `reference_script` if the reply is empty, reads like a refusal/disclaimer, or is an implausible length. Keeps the linear round progression from getting stuck on a bad generation.
- Both are heuristic (keyword/length-based), not semantic classifiers — documented as a known limitation in README.

**Content moderation** (`backend/content_moderation.py`) — gate for adding new material to `topics.py`, not a runtime filter on user chat input. Two layers: a local keyword blocklist (`scan_text`), then (if an API key is configured) a semantic check via `llm_client.moderate_content`. Exposed two ways: the standalone `validate_topics.py` script (batch-scans everything currently in `topics.py`, skipping `[TODO]` placeholders) and the `/api/admin/moderate` endpoint (checks a single piece of text before it's committed to `topics.py`; not user-facing).

**Session storage** — see "Session persistence" above; no longer wiped on restart.

**Frontend** (`frontend/index.html`) — single-file vanilla JS app. Two-panel layout: topic shelf (left) and chat panel (right) with a progress path (stepping stones showing round progress). Calls three API endpoints (`/api/topics`, `/api/start`, `/api/chat`). No build step, no framework. Unchanged by this round of backend work — response shapes from `/api/start` and `/api/chat` are identical.

## Key design decisions

- **Mock-first development**: the entire multi-round flow, state transitions, and frontend can be validated before connecting any LLM — mock mode returns the exact scripts from `topics.py`.
- **OpenAI-compatible API abstraction**: switching LLM providers means changing three env vars, not code.
- **CORS wide open** (`allow_origins=["*"]`) — intentional for local dev; documented with a comment to lock down before production.
- **Topic content is code, not data**: topics are hardcoded in `topics.py`. The planned future path is parent-uploaded content → vector DB → RAG retrieval, but only after validating the multi-round chat experience first (per README).
- **No new dependencies**: session persistence, guardrails, and content moderation all rely on the standard library (`sqlite3`, `re`, `json`) plus the LLM client already in place — `requirements.txt` is unchanged.
- **Guardrails and moderation are heuristic, not ML classifiers**: chosen for zero added latency/cost on the hot path. If false negatives turn out to be common, the natural upgrade path is a dedicated small-model scoring call, not a rewrite of the surrounding architecture.
