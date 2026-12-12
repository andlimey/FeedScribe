# model-catalog-check Specification

## Purpose

Check the configured OpenRouter models (`llm.models`) against OpenRouter's public model catalog on every run, so that removed models are never sent to OpenRouter and the run fails open when the catalog can't be fetched or trusted. Also provides the `feedscribe check-models` command for running the check by hand.

## Requirements

### Requirement: Fetch the OpenRouter model catalog at startup
Before the `poll` and `process` commands build the pipeline, the system SHALL fetch the public OpenRouter model catalog from the fixed URL `https://openrouter.ai/api/v1/models` over HTTPS with certificate verification. The request MUST NOT include any API key or other credential. The request MUST time out after at most 10 seconds, and the system MUST read no more than 8 MiB of response body.

#### Scenario: Catalog fetched successfully
- **WHEN** `feedscribe poll` starts and the catalog endpoint returns a valid JSON body within the timeout
- **THEN** the system parses the `data` array and uses it to check the configured models

#### Scenario: No credentials sent
- **WHEN** the catalog request is made
- **THEN** the request carries no `Authorization` header and no API key in the URL

#### Scenario: Oversized response
- **WHEN** the catalog response body exceeds 8 MiB
- **THEN** the system stops reading, treats the check as unavailable, and continues as if the fetch had failed

### Requirement: Classify each configured model
For each model ID in `llm.models`, the system SHALL assign exactly one of these statuses, checked in this order: `missing` (the ID is not in the catalog), `expiring` (the catalog entry has a non-null `expiration_date`), `no-longer-free` (the ID ends in `:free` but its prompt or completion price is not zero), or `ok`.

#### Scenario: Model removed from catalog
- **WHEN** `openai/gpt-oss-20b:free` is configured and is absent from the catalog
- **THEN** it is classified `missing`

#### Scenario: Model scheduled for retirement
- **WHEN** a configured model's catalog entry has `expiration_date` set to a valid ISO-8601 date
- **THEN** it is classified `expiring`, and the report includes that date

#### Scenario: Free variant now charges
- **WHEN** a configured ID ends in `:free` and its catalog prompt price is `"0.0000001"`
- **THEN** it is classified `no-longer-free`

#### Scenario: Malformed catalog fields
- **WHEN** a catalog entry's `pricing` or `expiration_date` cannot be parsed
- **THEN** that field is ignored for classification, and the classification does not raise an error

### Requirement: Remove missing models before calling OpenRouter
The system SHALL pass only the configured models not classified `missing` to `OpenRouterProvider`, keeping their configured order. Models classified `expiring` or `no-longer-free` SHALL still be passed through.

#### Scenario: One dead model in the chain
- **WHEN** the configured chain is `[A, B, C]` and only `B` is `missing`
- **THEN** `OpenRouterProvider` receives `[A, C]`

#### Scenario: All models dead
- **WHEN** every configured model is classified `missing`
- **THEN** the command exits with an error before processing any video, and the error message names each missing model ID

### Requirement: Fail open when the check cannot run
If the catalog cannot be fetched, parsed, or trusted, the system SHALL skip the check, log a single notice, and pass the configured models through unchanged. A catalog with fewer than 50 entries SHALL be treated as untrustworthy.

#### Scenario: Network timeout
- **WHEN** the catalog request times out
- **THEN** the run continues with the configured model list unchanged, and no model is reported as missing

#### Scenario: Truncated or empty catalog
- **WHEN** the catalog parses but its `data` array has fewer than 50 entries
- **THEN** the check is skipped, and no model is reported as missing or removed

#### Scenario: Invalid JSON
- **WHEN** the catalog response is not valid JSON or lacks a `data` array
- **THEN** the check is skipped, and the run continues with the configured model list

### Requirement: Manual check-models command
The system SHALL provide `feedscribe check-models`, which runs the catalog check against `config.yaml` (or `--config`), prints one line per configured model with its status, and requires no API keys. It SHALL exit with status 1 if any model is `missing` or the check could not run, and status 0 otherwise. It MUST NOT send email.

#### Scenario: All models healthy
- **WHEN** the user runs `feedscribe check-models` and every configured model is `ok`
- **THEN** each model is printed with status `ok`, and the command exits 0

#### Scenario: A model is missing
- **WHEN** the user runs `feedscribe check-models` and one configured model is `missing`
- **THEN** the report shows it as `missing`, and the command exits 1

#### Scenario: Catalog unreachable
- **WHEN** the user runs `feedscribe check-models` and the catalog fetch fails
- **THEN** the command prints that the check could not run, and exits 1
