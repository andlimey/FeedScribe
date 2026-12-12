# model-health-alerts Specification

## Purpose

Tell the owner about model problems found by the catalog check, without them reading logs: GitHub Actions warning annotations on every run, and one alert email from each scheduled poll. All catalog- and config-derived text is escaped for the channel it appears in.

## Requirements

### Requirement: GitHub Actions warning annotations
For every configured model classified `missing`, `expiring`, or `no-longer-free`, the `poll`, `process`, and `check-models` commands SHALL print one GitHub Actions workflow command, `::warning title=FeedScribe model check::<message>`, to standard output. The message MUST be escaped per GitHub's workflow-command rules (`%` → `%25`, `\r` → `%0D`, `\n` → `%0A`), so no catalog- or config-derived text can start a new workflow command.

#### Scenario: Dead model annotated
- **WHEN** `feedscribe poll` runs and `openai/gpt-oss-20b:free` is `missing`
- **THEN** stdout contains a single `::warning` line naming that model and stating that it no longer exists on OpenRouter

#### Scenario: Injection attempt in catalog data
- **WHEN** a catalog `expiration_date` value contains a newline followed by `::error::pwned`
- **THEN** the value is either rejected as an invalid date or escaped so that it stays on the same output line, and no separate `::error::` line is printed

#### Scenario: Healthy run
- **WHEN** every configured model is `ok`
- **THEN** no `::warning` line is printed

### Requirement: Alert email from scheduled poll
When `feedscribe poll` finds at least one model classified `missing`, `expiring`, or `no-longer-free`, the system SHALL send one alert email per run through `EmailNotifier.send_alert`, using the existing Resend sender and recipient. The email SHALL list each affected model, its status, and the action to take (edit `llm.models` in `config.yaml`). The `process` and `check-models` commands MUST NOT send alert emails.

#### Scenario: Poll with problems
- **WHEN** `feedscribe poll` runs and one model is `missing` and another is `expiring`
- **THEN** exactly one alert email is sent, and it lists both models with their statuses

#### Scenario: Process does not email
- **WHEN** `feedscribe process <url>` runs and a model is `missing`
- **THEN** warning annotations are printed, but no alert email is sent

#### Scenario: Check skipped
- **WHEN** the catalog check could not run (fail open)
- **THEN** no alert email is sent

### Requirement: Alert failures do not block processing
Sending the alert email SHALL NOT prevent video processing. If `send_alert` raises an exception, the system SHALL log the failure as a GitHub warning annotation and continue the poll.

#### Scenario: Resend outage during alert
- **WHEN** `send_alert` raises an exception
- **THEN** a warning annotation records the failure, and `poll` goes on to process new videos

### Requirement: Alert email content is escaped
Every value from the catalog or config that appears in the alert email SHALL be HTML-escaped in the HTML body. The subject SHALL be a fixed string plus a count, with no catalog-derived text.

#### Scenario: Markup in model data
- **WHEN** a value shown in the alert contains `<img src=x>`
- **THEN** the HTML body contains `&lt;img src=x&gt;`, not a rendered tag

#### Scenario: Subject line
- **WHEN** an alert reports two problems
- **THEN** the subject is `FeedScribe: 2 model issue(s) need attention`
