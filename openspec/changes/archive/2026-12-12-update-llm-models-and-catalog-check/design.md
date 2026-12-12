## Context

FeedScribe runs only inside GitHub Actions (`poll.yml` twice a week, `process.yml` on pushes to `queue.txt`). `llm.models` is passed unchanged to OpenRouter's `chat.send(models=[...])`, and OpenRouter handles fallback between the listed models. Nothing checks that the listed IDs still exist. As of 2026-12-12, `openai/gpt-oss-20b:free` has been removed, so the chain has quietly been relying on Nemotron alone.

`_build_pipeline()` in `feedscribe/cli.py` is where every component is created. It loads `.env` and the config, then reads the API keys. `process.yml` calls `feedscribe process` once per queued URL, so anything done at startup runs N times per queue push.

OpenRouter's catalog endpoint `GET https://openrouter.ai/api/v1/models` is public and needs no key. It currently returns about 466 models (about 0.9 MB). Each entry includes `id`, `pricing.prompt`/`pricing.completion` (decimal strings), `context_length`, and `expiration_date` (null or an ISO date).

## Goals / Non-Goals

**Goals:**
- Replace the stale model chain with current free models plus a cheap paid backup.
- Detect missing, expiring, and no-longer-free models on every run, and never send a missing ID to OpenRouter.
- Reach the owner without them reading logs: GitHub annotations every time, and one email per scheduled poll.
- Make sure the check can never be the reason a run fails, unless every configured model is confirmed missing.
- Treat all catalog data as untrusted, and fix the two existing security problems found while reviewing.

**Non-Goals:**
- Picking replacement models automatically. The check reports problems; a human edits `config.yaml`.
- Checking that a model *works* (rate limits, quality, live provider status). This only checks the catalog.
- Avoiding repeat alerts across runs. Repeating twice a week until fixed is acceptable and acts as a reminder.
- Changing the workflow YAML files.

## Decisions

### D1. Model chain: two free models from different companies, then a paid backup
`nemotron-3-ultra-550b-a55b:free` → `gemma-4-31b-it:free` → `anthropic/claude-haiku-5.5`.
- *Why Gemma over other free options:* it comes from Google rather than NVIDIA, so an outage is less likely to hit both free slots. Its 256K context covers a 2-hour transcript (about 30–40K tokens). `meta/muse-ember-1.1:free` is newer but built for coding and agent tasks, so its note quality is unproven. `openrouter/free` picks a model at random, so quality would vary.
- *Why Haiku 5.5 for the backup:* it has the same $0.10/$0.50 per million token price as the outgoing `gemini-2.5-flash-lite` (about $0.0055 per video) and is built for summarisation. `openai/gpt-6-luna` is an equal swap on price. `qwen/qwen4-35b-a3b` is about 4× cheaper, but the saving is about 7¢ a month and the quality is less proven.

### D2. Standalone `feedscribe/llm/catalog.py`, called from the CLI layer
It holds a pure function `classify(configured, catalog) -> CatalogReport` plus a thin `fetch_catalog() -> list[dict] | None` that does the network call. `cli.py` calls both after `load_config()` and before it builds `OpenRouterProvider`.
- *Alternative: a Pydantic validator in `config.py`.* Rejected because loading the config would then touch the network, and every config test would need mocking.
- *Alternative: inside `OpenRouterProvider.__init__`.* Rejected because that class only exists to generate notes, and `check-models` must run without `OPENROUTER_API_KEY`.
- `check-models` calls the same two functions but **not** `_build_pipeline()`, so it needs no secrets.

### D3. Four statuses with a fixed order of checks; only `missing` changes behaviour
`missing` > `expiring` > `no-longer-free` > `ok`. Only `missing` models are removed. Expiring models still work until their date, and a `:free` ID that now charges still works and is capped by account credit, so both are reported but kept. Prices are parsed with `decimal.Decimal`, and anything unparseable is ignored for that field (never raises an error).

### D4. Fail open, with a sanity floor
Any problem fetching, parsing, or trusting the catalog → return `None` → configured list passes through unchanged, and one notice is printed. A catalog with fewer than 50 entries counts as untrustworthy, because a partial or broken response would otherwise mark every model `missing` and stop a run that would have worked. Only a **trustworthy** catalog that confirms **every** configured model is missing stops the run. In that case OpenRouter would have rejected the request anyway, so stopping early gives a clearer error.

### D5. Alerts: annotations everywhere, email only from `poll`
- **Annotations** (`::warning title=FeedScribe model check::…`) are printed by `poll`, `process`, and `check-models`. They cost nothing, show on the run summary page, and are harmless outside Actions.
- **Email** comes only from `poll`. `process.yml` runs once per queued URL, so emailing from `process` would send duplicate alerts. The scheduled poll runs twice a week, so a problem reaches the inbox within about 4 days. `check-models` is run by hand, so its terminal output is enough.
- `send_alert(subject, problems)` is a new method on `EmailNotifier` using the same Resend setup. Exceptions from it are caught and printed as an annotation, so a broken alert never stops notes being processed.
- *Alternative: a footer in the next notes email.* Rejected because weeks with no new videos would send nothing.

### D6. Security posture

The catalog is **untrusted remote input**, and so is anything shaped by YouTube content. Threats and mitigations:

| # | Threat | Mitigation |
|---|---|---|
| S1 | **API key leakage**: sending `OPENROUTER_API_KEY` to the catalog endpoint, or logging it | The catalog request is built explicitly with no auth header and no query string. The endpoint is public. The URL is a hardcoded constant, not taken from config. |
| S2 | **TLS downgrade / man-in-the-middle** | Hardcoded `https://` URL. Use `urllib.request.urlopen` with the default `ssl.create_default_context()` (certificate and hostname checks on). Never disable verification. Redirects to non-HTTPS URLs are refused by checking `response.geturl()` starts with `https://openrouter.ai/`. |
| S3 | **Resource exhaustion**: a huge or slow response | 10 s timeout. Read at most 8 MiB + 1 byte and treat anything larger as unavailable (fail open). 8 MiB is about 9× today's size. |
| S4 | **Workflow-command injection**: catalog text containing `\n::…::` that starts a new GitHub Actions command | Escape every annotation message per GitHub's rules (`%`→`%25`, `\r`→`%0D`, `\n`→`%0A`). Also, `expiration_date` must match `^\d{4}-\d{2}-\d{2}([T ][\d:.+\-Z]*)?$` before use, otherwise it is ignored. Model IDs in messages come from our own `config.yaml`, not the catalog. |
| S5 | **HTML injection in the alert email** | `html.escape()` every dynamic value. The subject is a fixed template plus an integer count. |
| S6 | **Malicious or partial catalog causing denial of service** (marking every model missing) | Floor of 50 entries (D4). Only a confirmed all-missing result stops the run, and OpenRouter would have rejected it anyway. |
| S7 | **Unexpected JSON types** crashing the run | Validate structure defensively (`data` is a list, entries are dicts, `id` is a str). Anything else → skip that entry or fail open. Use `json.loads` only (no pickle, YAML, or eval). |
| S8 | *(existing)* **Raw HTML from LLM output rendered into the notes email.** Verified: `MarkdownIt()` uses the `commonmark` preset with `html=True`, so `<img src=x onerror=…>` passes straight through. Transcripts are attacker-controllable (anyone can upload a video), so prompt injection could plant tracking pixels or phishing markup in the owner's inbox. | Build the renderer with `MarkdownIt("commonmark", {"html": False}).enable("linkify")`. markdown-it's built-in link check already blocks `javascript:` and `data:` URLs (verified). Escape `notes.filename` in the subtitle. The `.md` attachment stays raw (it is plain text for Obsidian, not rendered here). |
| S9 | *(existing)* **No timeout on YouTube Data API calls**: a hung connection keeps the Actions job running until its 6-hour limit | Add `timeout=30` to `urlopen` in `feedscribe/sources/youtube.py`. |

Not changed, noted for the record: the YouTube API key is sent as a query parameter (`?key=`), as the API requires. It is never printed. Error messages built from `HTTPError` must not include the full URL. This should be checked while doing task 6.

## Risks / Trade-offs

- [Catalog endpoint changes shape] → The structure checks fail open, so the run is unaffected and only the check stops working. The "could not run" notice and `check-models` exiting 1 make this visible.
- [False "missing" from a transient partial response that passes the 50-entry floor] → The worst case is that one healthy model is dropped for a single run while the others still serve it. The alert email might falsely report it, and the next run clears it.
- [Repeat alert emails every poll until config is fixed] → Accepted (see Non-Goals). The fix is a one-line config edit.
- [Disabling raw HTML changes rendering if the LLM ever deliberately uses HTML (for example `<br>`)] → The prompt asks only for Markdown, and the tags show as escaped text, not lost content. This is acceptable.
- [Extra ~1 s and 0.9 MB per CLI invocation] → Negligible at twice a week. For a large queue push it is N downloads, which is still acceptable.
- [Gemma 4 / Haiku 5.5 note quality not yet seen in this pipeline] → Run `feedscribe process <url> --force` once locally per model before merging (task 7).

## Migration Plan

1. Merge. The config change and the code take effect on the next workflow run; no data migration.
2. Run `feedscribe check-models` locally after merging; expect all three `ok`.
3. Rollback: revert the commit. The state file format is unchanged, so rolling back is safe.
