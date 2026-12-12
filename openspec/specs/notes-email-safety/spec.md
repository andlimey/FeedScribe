# notes-email-safety Specification

## Purpose

Keep untrusted content (LLM output shaped by YouTube transcripts, and video titles) from becoming live markup in the notes email, and stop YouTube Data API calls from hanging unattended GitHub Actions jobs.

## Requirements

### Requirement: Notes email does not render raw HTML
When rendering LLM-generated Markdown into the notes email body, the system SHALL disable raw HTML. Any HTML tags in the Markdown MUST appear as escaped text, not as live markup. Standard Markdown formatting (headings, lists, emphasis, code, links) SHALL keep rendering as before.

#### Scenario: Injected image tag
- **WHEN** the generated notes contain `<img src="https://tracker.example/p.gif">`
- **THEN** the email HTML body contains the escaped text `&lt;img`, and there is no `<img` element

#### Scenario: Normal notes unchanged
- **WHEN** the generated notes contain only `## TL;DR`, bullet lists, and `**bold**`
- **THEN** the email body renders `<h2>`, `<ul>/<li>`, and `<strong>` elements as before

#### Scenario: Attachment untouched
- **WHEN** the notes contain raw HTML
- **THEN** the `.md` attachment still contains the original Markdown byte-for-byte (only the HTML body is sanitized)

### Requirement: Subtitle is escaped
The notes filename shown as the email subtitle SHALL be HTML-escaped before being placed in the email body.

#### Scenario: Title with markup characters
- **WHEN** the video title produces the filename `Pragmatic Engineer - A <b> & C.md`
- **THEN** the subtitle renders as `Pragmatic Engineer - A &lt;b&gt; &amp; C.md`

### Requirement: Bounded timeouts on YouTube Data API calls
Every HTTP request to the YouTube Data API SHALL set an explicit timeout of no more than 30 seconds.

#### Scenario: Hung API connection
- **WHEN** the YouTube Data API accepts the connection but never responds
- **THEN** the request fails with a timeout error within 30 seconds, not hanging the GitHub Actions job
