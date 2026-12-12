## 1. Model chain refresh

- [x] 1.1 Update `config.yaml` `llm.models` to `nvidia/nemotron-3-ultra-550b-a55b:free`, `google/gemma-4-31b-it:free`, `anthropic/claude-haiku-5.5`
- [x] 1.2 Update any tests or fixtures that reference the old model IDs, and the model examples in `CLAUDE.md` and the README if present

## 2. Catalog module (`feedscribe/llm/catalog.py`)

- [x] 2.1 Write tests first for `classify()`: missing, expiring (valid date), no-longer-free, ok, priority order, malformed pricing ignored, invalid or injected `expiration_date` ignored, configured order preserved in `usable`
- [x] 2.2 Implement `ModelStatus`, `ModelCheck`, `CatalogReport` (with `usable` and `problems`) and the pure `classify(configured, catalog)`, using `decimal.Decimal` for prices and the ISO-date regex from design S4
- [x] 2.3 Write tests for `fetch_catalog()` with `urlopen` mocked: success; timeout → `None`; HTTP error → `None`; invalid JSON → `None`; missing or non-list `data` → `None`; under 50 entries → `None`; body over 8 MiB → `None`; redirect to a host other than `https://openrouter.ai/` → `None`; request has no `Authorization` header
- [x] 2.4 Implement `fetch_catalog()`: hardcoded HTTPS URL constant, default SSL context, `timeout=10`, bounded `read(8 MiB + 1)`, `geturl()` check, structure validation, and every failure path returning `None`

## 3. Annotations

- [x] 3.1 Write tests for the escaping helper (`%`, `\r`, `\n`) and for an injection string that must stay on a single output line
- [x] 3.2 Implement `emit_warning(message)`, which prints `::warning title=FeedScribe model check::<escaped>`, and a message formatter per status

## 4. Alert email

- [x] 4.1 Write tests for `EmailNotifier.send_alert`: subject is `FeedScribe: N model issue(s) need attention`, the body lists each problem, `<img src=x>` in any value arrives escaped, and the Resend payload uses the existing from/to
- [x] 4.2 Implement `send_alert(problems)` with `html.escape` on every dynamic value

## 5. CLI wiring

- [x] 5.1 Write tests: `poll` with one missing model → the provider receives the filtered list, a warning is printed, `send_alert` is called once; `process` with the same → a warning is printed and `send_alert` is NOT called; all missing → exits with an error naming the IDs and processes nothing; catalog `None` → configured list unchanged, no alert; `send_alert` raising → warning printed and poll continues
- [x] 5.2 Add the check to `_build_pipeline()` (or a helper it calls) to filter models and print warnings, and have the `poll` command send the alert. Keep `_build_pipeline` usable by `process` without email
- [x] 5.3 Write tests for `check-models`: all ok → exit 0; missing → exit 1; catalog unreachable → exit 1; runs with no API key environment variables set; never calls Resend
- [x] 5.4 Implement the `check-models` Click command (with a `--config` option), without calling `_build_pipeline()`

## 6. Security hardening (existing issues)

- [x] 6.1 Write tests: notes containing `<img src="https://tracker.example/p.gif">` render as escaped text in the HTML body; normal Markdown still renders `<h2>`, `<li>`, `<strong>`; the `.md` attachment is unchanged; a filename containing `<b> &` is escaped in the subtitle
- [x] 6.2 Change the renderer to `MarkdownIt("commonmark", {"html": False}).enable("linkify")` and `html.escape` the subtitle in `feedscribe/notifiers/email.py`
- [x] 6.3 Write a test that every YouTube Data API `urlopen` call passes `timeout` ≤ 30
- [x] 6.4 Add `timeout=30` to `urlopen` in `feedscribe/sources/youtube.py`, and confirm no error message or log includes the request URL (which contains the API key)

## 7. Verification

- [x] 7.1 Run `python3 -m pytest`; everything passes
- [x] 7.2 Run `feedscribe check-models` against the live catalog; all three models report `ok`
- [ ] 7.3 Optionally, run `feedscribe process <url> --force` locally once with each model alone in `llm.models`, to compare note quality from Gemma 4 and Haiku 5.5 with Nemotron
- [x] 7.4 Update the `CLAUDE.md` architecture section to describe the catalog check, alerting, and the `check-models` command
