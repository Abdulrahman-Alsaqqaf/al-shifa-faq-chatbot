# Al-Shifa Medical Center — Technical Report

Review and implementation date: 26 November 2026. This report describes the current repository and separates delivered changes from future work. The application provides Arabic FAQ answers for a fictional medical-center dataset; it does not diagnose patients.

## 1. Backend: architecture, diagrams, explanations, and enhancements

### Request flow

```mermaid
flowchart TD
    Visitor[Arabic question] --> Entry{Entry point}
    Entry --> CLI[main.py: terminal]
    Entry --> Web[server.py: FastAPI]
    Web --> Validation[Validate nonempty question: maximum 2000 characters]
    Validation --> Worker[Run synchronous bot in threadpool]
    CLI --> Bot[src/bot.py: ShifaChatbot.ask]
    Worker --> Bot
    FAQ[data/faq.json: 21 FAQs] --> Index[Build local TF-IDF index once per bot]
    Index --> Retrieval[src/retriever.py: normalize and rank]
    Bot --> Retrieval
    Retrieval --> Gate{Matches above 0.15?}
    Gate -- No --> Local[FAQ fallback and contact numbers: no model call]
    Gate -- Yes --> Context[Top 3 questions and answers]
    Context --> Gemini[Gemini generation: temperature 0.0]
    Gemini --> Check{Empty response or NOT_FOUND?}
    Check -- Yes --> Fallback[FAQ fallback and contact numbers]
    Check -- No --> Answer[Return generated text]
    Gemini -. generation trace and token usage .-> Langfuse[Langfuse]
    Local --> Response[BotResponse]
    Fallback --> Response
    Answer --> Response
    Response --> Logs[Web requests: in-memory session logs and statistics]
```

The code follows a small service-oriented structure without a heavyweight framework around the bot. Entry points handle terminal or HTTP interaction, `ShifaChatbot` coordinates retrieval and generation, and `ArabicFAQRetriever` owns the local knowledge index. Both entry points reuse the same answer path.

The index combines word n-grams `(1, 2)` with character n-grams `(3, 5)`, weighted 0.65 and 0.35. The complete FAQ corpus is indexed at initialization, and each question is compared against every entry. Questions and keywords receive additional weight. At this dataset size, an external vector database is unnecessary.

Arabic normalization removes diacritics and tatweel, normalizes common letter forms and digits, and strips punctuation. The new shared search normalization additionally maps common expressions to the same vocabulary in both documents and queries. Examples verified by tests:

| User phrase | Retrieved topic |
|---|---|
| بكم السعر | Fees and payment |
| كم حق المعاينة | Fees and payment |
| بكام الكشف | Fees and payment |
| وين مكانكم | Location |
| ابي احجز | Booking |

This is lexical retrieval with explicit language aliases, **not general semantic embedding search**. Unknown paraphrases can still be missed. Lowering the model temperature would not fix that retrieval problem: it was already `0.0` before these changes.

When retrieval succeeds, the bot sends only the selected FAQ context to Gemini. The system prompt requests Arabic answers based exclusively on that context and requires `NOT_FOUND` when the answer is absent. Empty responses and that marker become the stored fallback message. Transient API errors receive up to three attempts with 1- and 2-second backoff; sustained overload returns an availability message. These controls reduce unsupported responses but do not independently validate every generated claim.

### HTTP modules and contracts

| Endpoint | Responsibility |
|---|---|
| `GET /` | Main Arabic chat/dashboard page |
| `POST /api/chat` | Validate the question, call the bot in a threadpool, record a completed response |
| `GET /api/logs` | All completed response records from this process, newest first |
| `GET /api/stats` | Aggregate current-process request metrics |
| `GET /api/faqs` | Center metadata and active FAQ entries |
| `GET /api/benchmark` | Saved local benchmark and projected model metrics |
| `GET /health` | Basic liveness response |
| `GET /dev/ui` | Synthetic UI preview, available only with `SHIFA_UI_PREVIEW=1` |

The bot is initialized during FastAPI lifespan startup. Blocking model work runs outside the async event loop. A lock protects log IDs and list updates. Langfuse buffers are flushed on shutdown. Local retrieval rejections appear in dashboard logs but do not produce a Gemini generation trace.

### Delivered enhancements and remaining opportunities

| Status | Enhancement | Practical effect |
|---|---|---|
| Delivered | Shared Arabic alias normalization | Handles common colloquial requests without another model/API dependency |
| Delivered | Regression tests for five additional phrases | Protects the reported price-question behavior and related intents |
| Delivered | HTTP question limit of 2,000 characters | Aligns the web composer with a bounded API input |
| Delivered | Explicitly gated preview route | Synthetic fixtures cannot write to live session logs or call Gemini |
| Recommended | Validate answer facts or return approved FAQ text directly | Stronger enforcement of FAQ-only information |
| Recommended | Assert expected answer content in the live evaluator | A non-fallback response alone does not prove correctness |
| Recommended | Explicit Gemini timeout/output budget and client closure | Bounded model work and clearer resource cleanup |
| Recommended | Server-side pagination, bounded retention and incremental statistics | Current browser pagination bounds DOM rows, but the server still retains/returns the complete in-memory log |
| Recommended before public deployment | Authentication and user/session isolation | Current logs are shared across users of the same server process |
| Recommended | Record API/network failures separately | Errors before `BotResponse` currently do not become dashboard log records |
| Recommended | Pin tested dependency versions | Reproducible installation across machines |

No database, distributed cache, queue, repository layer, or additional AI orchestration framework was introduced. The current separation is appropriate for the assignment; the next improvements should target correctness and measured operational limits.

### Verification and evidence limits

The combined local suite passed **23 tests**: 20 retrieval/schema checks and three web checks for preview isolation and question length. The new web tests were observed failing before implementation and passing afterward. Neither the live five-question Gemini evaluation nor Langfuse delivery was rerun during this frontend update. The README's historical five-question results remain labeled as historical.

The 1,000-question benchmark executes local retrieval and estimates LLM tokens/latency from a smaller calibration sample. It is not an end-to-end 1,000-answer accuracy test. Paid cost figures must state the pricing assumptions, and billable reasoning tokens can make an input/output-only projection incomplete. The FAQ still describes fees without numeric example prices; this earlier assignment gap was not changed by the frontend work.

## 2. Tools, libraries, modules, and technology stack

```mermaid
flowchart LR
    Browser[Browser: HTML + CSS + vanilla JS] --> API[FastAPI + Pydantic]
    API --> Service[Python chatbot service]
    Service --> Search[scikit-learn TF-IDF]
    Search --> JSON[Local JSON FAQ]
    Service --> SDK[google-genai]
    SDK --> Gemini[Gemini API]
    Service --> Traces[Langfuse SDK]
    API --> Uvicorn[Uvicorn ASGI server]
```

| Layer/tool | Role | Notes |
|---|---|---|
| Python | Backend runtime | Existing environment uses Python 3.13 |
| FastAPI | HTTP endpoints, lifecycle and static files | Reuses the CLI bot service |
| Pydantic | Request validation | Used directly through FastAPI's dependency stack |
| Uvicorn | ASGI development/application server | Declared as `uvicorn[standard]` |
| scikit-learn | Word/character TF-IDF and cosine similarity | No vector database or embedding API |
| google-genai | Gemini client and generation types | Configured model: `gemini-3.5-flash-lite`, API `v1beta` |
| Langfuse | Model-generation tracing and token telemetry | Dashboard key status is configuration status, not proof of trace delivery |
| python-dotenv | Read local environment configuration | `.env` stays outside Git |
| httpx | HTTP/network exceptions and FastAPI test client transport | Present in the existing dependency stack |
| Python standard library | JSON, paths, dataclasses, regex, timers, locks, CLI parsing | Avoids additional application layers |
| HTML5 / CSS / JavaScript | Arabic RTL frontend | No React, UI framework, build pipeline or runtime animation package |
| pytest | Local tests | Development install is documented in `requirements-dev.txt` |
| Node.js + headless Chrome | Development-only screenshot and layout checks | Not needed to run the Python app |
| Git | Version control | Existing retrieval edits were preserved |

Main project modules:

| File | Responsibility |
|---|---|
| `main.py` | Interactive CLI, UTF-8 handling, optional diagnostic metrics |
| `src/retriever.py` | Knowledge-file loading, Arabic normalization, indexing and ranking |
| `src/bot.py` | Prompt/context construction, Gemini calls, retries, fallback and telemetry |
| `server.py` | API, web assets, shared in-memory session logs and preview gating |
| `web/app.js` | Chat interaction, requests, log filtering/pagination, dialogs and export |
| `web/styles.css` | Canonical visual tokens, responsive layout, focus and motion rules |
| `web/dev-fixtures.js` | Isolated synthetic fetch responses and dataset toggle |
| `web/dev-smoke.js` | Opt-in browser interaction checks against synthetic data |
| `tests/test_retriever.py`, `tests/test_web.py` | Offline regression suite |
| `tests/run_eval.py` | Live five-question generation evaluation |
| `tests/run_benchmark.py` | Local 1,000-question retrieval benchmark and projections |

Development skills used: [Taste Skill](https://tasteskill.dev), [Design Engineering](https://aiforui.dev/skills), Break UI and mobile-native guidance. They guide authoring and review; they are not application dependencies. Codex performed the repository changes. Historical tools named in the README are retained as project history.

## 3. Frontend: chat, dashboard logs, resilience, and verification

### Visual direction and delivered behavior

The interface keeps the center's navy/teal identity, Arabic RTL navigation and existing endpoints. Shared tokens live in `web/styles.css`; `DESIGN.md` records the visual and behavior decisions. System fonts avoid an external font download. This is an operational chat application, so it keeps task-oriented tabs, messages and dialogs rather than adding marketing heroes or stock photos.

| Before | After | Why |
|---|---|---|
| Single-line input | Multiline composer, visible label, character count, 2,000-character limit | Supports pasted Arabic questions and clear input boundaries |
| Only the send button indicated work | Live waiting status, busy state and retry control | Makes request progress and failure recovery visible |
| Unbounded rendered log table | 25 rows per page, search and status filters | Keeps a 1,000-record fixture usable |
| Silent refresh failure | Visible loading/error status while keeping prior rows | Distinguishes stale data from an empty session |
| Very long questions expanded rows | Two-line previews with full question/answer in details | Scannable logs without losing content |
| Dialogs only visually covered the page | Focus trap, Escape, background inertness and focus restoration | Keyboard and assistive-technology navigation |
| Mixed-direction numbers and URLs | Isolated LTR tokens in message and detail text | Preserves phone-number and URL reading order |
| Generic report title | Explicit local benchmark and projected-usage labels | Avoids implying 1,000 live model calls |

Chat renders user/model content as text nodes; HTML-like strings are not executed, and Markdown is intentionally displayed as plain text. Enter sends and Shift+Enter inserts a line. Whitespace-only questions are ignored. Failed requests leave conversation context visible and provide a user-triggered retry. After a browser timeout, the warning explains that the server may still have received the request.

The dashboard searches question, answer and request ID. Filters select answered, fallback and locally rejected requests. Pagination affects display only; JSON export includes all loaded session records. New chat results update the log and counters. Refresh sequencing avoids replacing a newly received chat record with an older in-flight refresh. The table has contained scrolling and sticky headers; numeric figures are tabular. Dialogs expose raw JSON and matched FAQ scores as well as readable question/answer text.

### Stress-test surface and data boundaries

| Rendered value | Source/type | Limit or edge case |
|---|---|---|
| Question and composer count | Chat string | 2,000 characters in API validation and composer |
| Answer and error text | Model/API strings | No answer-length limit configured; long paragraphs and literal HTML-like text tested |
| Request ID and session counts | Integer metrics | No explicit upper bound; 1,000-record fixture |
| Timestamp | Serialized server datetime | Mixed time zones/invalid date fallback to dash |
| Tokens, duration and score | Numeric telemetry | Zero, large token counts, long durations; no explicit maximum |
| Route and result badges | Boolean response fields | Local / Gemini and answered / fallback states |
| Matched FAQ list | Retrieval results | Default top three; empty and long question text |
| FAQ questions, answers and category | JSON file | No explicit text-length maximum; search/no-results states |
| Pricing inputs | Numeric UI controls | Minimum zero; editable estimate, not a billing record |
| Log collection | All session records | Empty, one, 31 and 1,000-record fixtures; 25 displayed at once |
| Benchmark model/count/projections | Saved JSON report | Missing report produces a visible status |
| Loading and failure labels | Request lifecycle | Pending chat, API error and failed refresh |

Use the local preview after explicitly enabling `SHIFA_UI_PREVIEW=1`:

```text
http://127.0.0.1:8766/dev/ui?data=worst&tab=dashboard
```

The fixed development toggle supports **Demo data / Worst case / Empty / One / 1,000 rows / API error**, persists selection in the URL, and never loads on the main page. The preview overrides the fetch boundary and has no network fallback; synthetic chat does not call Gemini or enter real logs. `modal=1` opens details, `large=1` applies a 32px text stress setting, and `verify=1` runs browser interaction checks with `data=worst`.

### Verification and limitations

The opt-in browser smoke scenario passed **12 checks** covering the 25-row bound, next-page navigation, question search, no-results state, local filter, modal opening/inertness, focus trap, Escape/focus restoration, FAQ loading, pending chat feedback, reply/log-count updates and literal HTML handling. This is a synthetic frontend integration check; it does not establish Gemini answer quality or live service availability.

Taste Skill headless Chrome screenshots were inspected for the desktop dashboard and phone chat. Additional narrow/tablet/error/large-text captures are recorded in the local `.taste-skill/shots/` artifacts. The screenshot directory and temporary Chrome profiles are ignored by Git. Browser captures do not prove physical-phone keyboard, safe-area or iOS behavior; those require hardware testing. No dark theme was introduced.

The initial Taste marketing finish gate returned **`GATE: FAIL 23 (round 1 of 3)`**. Its findings include incompatible marketing requirements (full-screen hero grid, at most two actions, decorative moments, left-aligned headings, no chat-style scroll clipping), plus useful composer-label and preview-toggle findings that were corrected. The gate is not claimed as passing, no checker files were edited, and no findings were hidden by waivers. Operational app behavior takes precedence over converting the chat into a promotional landing page.

The dashboard remains a same-process session view: it has no authentication, durable storage, per-user isolation, background polling or server pagination. Refresh updates it on demand and when the dashboard is selected. Client pagination reduces rendered rows but does not bound server memory or network payload size. These are documented operational limits, not features implied by the redesign.
