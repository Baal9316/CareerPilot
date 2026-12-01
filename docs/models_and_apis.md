# Models & APIs

Every external service CareerPilot can talk to, where it's called, and what
happens when the key is missing. Configuration lives in `.env` (see
`.env.example`); nothing here is committed to the repo.

## Summary table

| Service | Env vars | Where called | Missing key? |
| --- | --- | --- | --- |
| Course chat LLM (Qwen3.6-35B-A3B) | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Profile build, Matches, Drafts (letters + suggestions), Networking (contacts), Chat | Clean "LLM is not configured" message; matching silently uses the deterministic fallback |
| OCR (dots.mocr) | `OCR_BASE_URL`, `OCR_MODEL`, `OCR_API_KEY` | Not called yet (reserved for scanned-PDF support) | No effect today |
| Embeddings (Nemotron-3-Embed) | `EMBED_BASE_URL`, `EMBED_MODEL`, `EMBED_API_KEY` | Not called by the current matching implementation | No effect |
| Reranker (Qwen3-VL-Reranker) | `RERANK_BASE_URL`, `RERANK_MODEL`, `RERANK_API_KEY` | Not called by the current matching implementation | No effect |
| Adzuna jobs API | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRY` | Jobs page (`jobdata.fetch_and_store_jobs`) | Falls back to the curated sample set with a visible notice |
| SQLite | `DATABASE_PATH` | everywhere (via `db.py`) | Defaults to `data/careerpilot.db`, created automatically |

## Course chat LLM — the one the app actually depends on

- **Endpoint:** `LLM_BASE_URL` (default `http://dobolyi.com:9001/v1`, the
  course's OpenAI-compatible chat service)
- **Model:** `LLM_MODEL` (default `cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit`)
- **Authentication:** `LLM_API_KEY` (course class key)

**Call sites** (each uses the `careerpilot.llm` client, never its own):

| Feature | Module → function |
| --- | --- |
| AI profile build + target roles (T08) | `profiling.build_profile` / `extract_profile` / `infer_target_roles` |
| Match explanation (T11) | `matching.match_resume_to_job` (LLM path) |
| Cover letters (T12) | `cover_letters.build_cover_letter` |
| Resume suggestions (T13) | `suggestions.generate_improvements` |
| Contact import (T22) | `contacts.extract_contact_draft` |
| Career chat (T14) | Chat page |

All calls go through `llm.LlmClient.complete_json` with JSON response
format, validated by pydantic models and retried once on model-side failure
(`llm.validated_json`). The response budget is generous (`max_tokens` 4096)
because the course model reasons before it answers.

**When the key is missing or the request fails:**

- Profile build / cover letters / suggestions / contact import show a
  readable error in the app (`LLM is not configured — set LLM_BASE_URL,
  LLM_MODEL and LLM_API_KEY in .env`) — nothing crashes.
- Matching **degrades gracefully instead of erroring**: it falls back to a
  deterministic keyword-overlap score, explicitly labeled "automated keyword
  estimate" so the user knows it isn't AI-generated.
- The app itself always boots and runs; no page requires the key to render.

## OCR (dots.mocr) — configured, not yet wired

`OCR_BASE_URL` (port 9005) is reserved for reading scanned, image-only PDFs.
Current resume extraction (`parsing.py`) supports text-layer PDFs and DOCX
only; a scanned PDF shows a clear "no extractable text" message. Wiring OCR
in is future work — no code calls it today, so a missing key has no effect.

## Embeddings & reranker — configured, not used by matching

The `.env.example` documents the course embedding (port 9002) and reranker
(port 9004) services. The shipped matching implementation (T11) uses the
chat LLM for scoring and a keyword-overlap fallback — it does not call the
embedding or rerank endpoints. These are available for future features;
missing keys have no effect today.

## Adzuna jobs API (optional)

- **Vars:** `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRY` (default `us`)
- **Called by:** `jobdata.fetch_and_store_jobs` (Jobs page), one query per
  confirmed target role.

**When missing or failing:** the page falls back to the curated dataset in
`data/sample_jobs.json` and shows an explicit notice ("No Adzuna API key
configured — showing curated sample jobs" / "Adzuna API unavailable…"). If
you supply keys, postings are fetched live; if you then evaluate the repo,
the keys you used are your own — project keys are never committed, and any
non-class key you obtain is submitted to the instructor via Canvas only.

## SQLite

`DATABASE_PATH` names the local database file. Missing → default
`data/careerpilot.db`; parent directory and tables are created automatically
(`db.init_db` runs migrations up to schema v3). Real data lives only in this
local file — never in git (`.db` files are gitignored; the repo ships only
the sample job dataset).

## Security notes

- Port **9000 is reserved** for the local agent tooling (Hermes) — `config.py`
  rejects any base URL that uses it.
- API keys are masked in `Settings.__repr__` and must never be logged.
- AI output is advisory: the UI labels it as such, and the factuality check
  in resume suggestions flags numbers/employers/tools absent from the resume.
