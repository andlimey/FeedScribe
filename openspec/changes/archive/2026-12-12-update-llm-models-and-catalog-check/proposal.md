## Why

The model list in `config.yaml` has gone out of date without anyone noticing. `openai/gpt-oss-20b:free` has been removed from OpenRouter, and `google/gemini-2.5-flash-lite` (2025) has newer replacements at the same price. This is the second time a free model has disappeared (see commit `0d958b1`), and each time it was found by hand. The pipeline runs unattended in GitHub Actions, so it needs to notice dead or retiring models itself and tell the owner, not quietly lose its fallback.

## What Changes

- **Model chain refresh** (`config.yaml`): `llm.models` becomes
  1. `nvidia/nemotron-3-ultra-550b-a55b:free` (kept; strongest free model, 1M context)
  2. `google/gemma-4-31b-it:free` (replaces the removed `gpt-oss-20b:free`; from a different company, so an outage is less likely to hit both)
  3. `anthropic/claude-haiku-5.5` (paid backup, replaces `gemini-2.5-flash-lite`; about $0.0055 per video, roughly the same cost)
- **Startup model catalog check**: before the pipeline is built, fetch OpenRouter's public model list and classify each configured model as *missing*, *expiring* (has an `expiration_date`), *no longer free* (a `:free` name with a non-zero price), or *ok*. Missing models are removed from the list sent to OpenRouter. If none remain, the run stops with a clear error. If the check itself fails (network, timeout, malformed or implausibly small response), it is skipped and the configured list is used unchanged (fail open).
- **Alerting**:
  - Every problem is printed as a GitHub Actions `::warning::` annotation, which shows on the run's summary page.
  - `feedscribe poll` (the scheduled run) also sends a separate alert email through a new `EmailNotifier.send_alert`. `feedscribe process` only prints annotations, so a queue of N URLs doesn't send N copies of the same alert.
- **New `feedscribe check-models` command**: runs the check by hand, prints the report, and exits with an error if any configured model is missing. It sends no email.
- **Security hardening** (found while reviewing this change):
  - The notes email renderer currently passes raw HTML from LLM output into the email body. Transcripts are untrusted input that can steer what the LLM writes (prompt injection), so raw HTML will be disabled and the subtitle (built from the video title) will be escaped.
  - The YouTube Data API calls have no timeout; a bounded timeout will be added.

## Capabilities

### New Capabilities
- `model-catalog-check`: checking the configured OpenRouter models against the live model list, classifying each one, removing missing ones, failing open when the check can't run, and the `check-models` command.
- `model-health-alerts`: how model problems reach the owner (GitHub annotations and the alert email), including which commands send email and how untrusted catalog data is escaped in each.
- `notes-email-safety`: the notes email does not render raw HTML from LLM output, and untrusted text fields are escaped.

### Modified Capabilities
<!-- None: openspec/specs/ is empty; no existing specs to modify. -->

## Impact

- **Code**: new `feedscribe/llm/catalog.py`; `feedscribe/cli.py` (`_build_pipeline`, new `check-models` command); `feedscribe/notifiers/email.py` (`send_alert`, safer rendering); `feedscribe/sources/youtube.py` (timeout).
- **Config**: `config.yaml` `llm.models` changes; no schema change.
- **Dependencies**: none new (stdlib `urllib`, `json`, `html`, `decimal`).
- **Network**: one extra unauthenticated HTTPS GET to `openrouter.ai` per CLI run (about 0.9 MB response).
- **Cost**: paid-backup spending stays roughly the same (cents per month, only when both free models fail).
- **Workflows**: `poll.yml` and `process.yml` need no changes; annotations work because the CLI already runs inside the job step.
- **Tests**: new tests for catalog parsing, classification, fail-open paths, annotation escaping, alert email escaping, and HTML-disabled rendering. All network calls are mocked.
