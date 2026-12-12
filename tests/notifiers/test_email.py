import base64
import pytest
from unittest.mock import patch

from feedscribe.notifiers.email import EmailNotifier
from feedscribe.models import ContentItem, Notes
from datetime import datetime, timezone


@pytest.fixture
def item():
    return ContentItem(
        id="abc123",
        title="Why You Should Index",
        url="https://youtube.com/watch?v=abc123",
        source="youtube",
        channel="rational_reminder",
        published_at=datetime(2026, 6, 19, tzinfo=timezone.utc),
    )


@pytest.fixture
def notes():
    return Notes(
        content_id="abc123",
        filename="rational_reminder_why_you_should_index.md",
        markdown="---\ndate: 2026-06-19\n---\n\n## TL;DR\nSummary here.",
    )


@pytest.fixture
def notifier():
    return EmailNotifier(
        api_key="test-key",
        from_email="from@example.com",
        to_email="to@example.com",
    )


def test_subject_format(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)

    subject = mock_send.call_args[0][0]["subject"]
    assert subject == "FeedScribe [Rational Reminder]: Why You Should Index"


def test_recipient(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)

    call_args = mock_send.call_args[0][0]
    assert call_args["to"] == ["to@example.com"]
    assert call_args["from"] == "from@example.com"


def test_html_body_rendered(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)

    html = mock_send.call_args[0][0]["html"]
    assert "<" in html


def test_attachment_filename(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)

    attachments = mock_send.call_args[0][0]["attachments"]
    assert len(attachments) == 1
    assert attachments[0]["filename"] == "rational_reminder_why_you_should_index.md"


def test_attachment_content_is_base64(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)

    content = mock_send.call_args[0][0]["attachments"][0]["content"]
    expected = base64.b64encode(notes.markdown.encode("utf-8")).decode("ascii")
    assert content == expected


def test_channel_name_title_cased_in_subject(notifier, item, notes):
    item2 = item.model_copy(update={"channel": "pragmatic_engineer"})
    notes2 = notes.model_copy(update={"filename": "pragmatic_engineer_test.md"})
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item2, notes2)

    subject = mock_send.call_args[0][0]["subject"]
    assert "[Pragmatic Engineer]" in subject


# --- send_alert ---------------------------------------------------------------


ALERT_MESSAGES = [
    "Model gone/model no longer exists on OpenRouter and was skipped.",
    "Model old/model is scheduled to be retired on 2027-01-15.",
]


def test_alert_subject_counts_issues(notifier):
    with patch("resend.Emails.send") as mock_send:
        notifier.send_alert(ALERT_MESSAGES)

    assert mock_send.call_args[0][0]["subject"] == "FeedScribe: 2 model issue(s) need attention"


def test_alert_uses_configured_sender_and_recipient(notifier):
    with patch("resend.Emails.send") as mock_send:
        notifier.send_alert(ALERT_MESSAGES)

    payload = mock_send.call_args[0][0]
    assert payload["from"] == "from@example.com"
    assert payload["to"] == ["to@example.com"]
    assert "attachments" not in payload


def test_alert_body_lists_every_problem(notifier):
    with patch("resend.Emails.send") as mock_send:
        notifier.send_alert(ALERT_MESSAGES)

    html = mock_send.call_args[0][0]["html"]
    assert "gone/model" in html
    assert "2027-01-15" in html
    assert "config.yaml" in html


def test_alert_body_escapes_markup(notifier):
    with patch("resend.Emails.send") as mock_send:
        notifier.send_alert(["Model <img src=x> & friends"])

    html = mock_send.call_args[0][0]["html"]
    assert "&lt;img src=x&gt; &amp; friends" in html
    assert "<img" not in html


# --- notes email safety -----------------------------------------------------------


def _rendered_html(notifier, item, notes):
    with patch("resend.Emails.send") as mock_send:
        notifier.send(item, notes)
    return mock_send.call_args[0][0]


def test_raw_html_in_notes_is_escaped(notifier, item, notes):
    injected = notes.model_copy(
        update={"markdown": '## TL;DR\nHi <img src="https://tracker.example/p.gif" onerror="alert(1)">'}
    )
    html_body = _rendered_html(notifier, item, injected)["html"]
    assert "<img" not in html_body
    assert "&lt;img" in html_body


def test_markdown_formatting_still_renders(notifier, item, notes):
    md = notes.model_copy(update={"markdown": "## TL;DR\n- one\n- **two**\n"})
    html_body = _rendered_html(notifier, item, md)["html"]
    assert "<h2>TL;DR</h2>" in html_body
    assert "<li>one</li>" in html_body
    assert "<strong>two</strong>" in html_body


def test_attachment_keeps_raw_markdown(notifier, item, notes):
    raw = "## TL;DR\n<b>raw</b>"
    payload = _rendered_html(notifier, item, notes.model_copy(update={"markdown": raw}))
    decoded = base64.b64decode(payload["attachments"][0]["content"]).decode("utf-8")
    assert decoded == raw


def test_subtitle_filename_is_escaped(notifier, item, notes):
    tricky = notes.model_copy(update={"filename": "Pragmatic Engineer - A <b> & C.md"})
    html_body = _rendered_html(notifier, item, tricky)["html"]
    assert "Pragmatic Engineer - A &lt;b&gt; &amp; C.md" in html_body
