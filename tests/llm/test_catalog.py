import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest

from feedscribe.llm.catalog import (
    CATALOG_URL,
    MAX_CATALOG_BYTES,
    MIN_CATALOG_ENTRIES,
    ModelStatus,
    classify,
    describe,
    fetch_catalog,
)

FREE = {"prompt": "0", "completion": "0"}
PAID = {"prompt": "0.0000001", "completion": "0.0000005"}


def entry(model_id, pricing=FREE, expiration_date=None):
    return {"id": model_id, "pricing": pricing, "expiration_date": expiration_date}


def filler(n=MIN_CATALOG_ENTRIES):
    return [entry(f"filler/model-{i}", PAID) for i in range(n)]


# --- classify ---------------------------------------------------------------


def test_missing_model():
    report = classify(["openai/gpt-oss-20b:free"], filler())
    assert report.checks[0].status is ModelStatus.MISSING


def test_ok_model():
    report = classify(["a/b:free"], [entry("a/b:free")])
    assert report.checks[0].status is ModelStatus.OK
    assert report.problems == []


def test_expiring_model_reports_date():
    report = classify(["a/b"], [entry("a/b", PAID, "2027-01-15")])
    check = report.checks[0]
    assert check.status is ModelStatus.EXPIRING
    assert check.expiration_date == "2027-01-15"


def test_expiring_model_accepts_iso_datetime():
    report = classify(["a/b"], [entry("a/b", PAID, "2027-01-15T00:00:00Z")])
    assert report.checks[0].status is ModelStatus.EXPIRING


def test_free_model_now_charging():
    report = classify(["a/b:free"], [entry("a/b:free", {"prompt": "0.0000001", "completion": "0"})])
    assert report.checks[0].status is ModelStatus.NO_LONGER_FREE


def test_paid_model_without_free_suffix_is_ok():
    report = classify(["a/b"], [entry("a/b", PAID)])
    assert report.checks[0].status is ModelStatus.OK


def test_expiring_takes_priority_over_no_longer_free():
    report = classify(["a/b:free"], [entry("a/b:free", PAID, "2027-01-15")])
    assert report.checks[0].status is ModelStatus.EXPIRING


def test_malformed_pricing_is_ignored():
    report = classify(["a/b:free"], [entry("a/b:free", {"prompt": "lots", "completion": None})])
    assert report.checks[0].status is ModelStatus.OK


def test_non_dict_pricing_is_ignored():
    report = classify(["a/b:free"], [entry("a/b:free", "free!")])
    assert report.checks[0].status is ModelStatus.OK


@pytest.mark.parametrize(
    "bad_date",
    [
        "soon",
        "2027-01-15\n::error::pwned",
        "2027-01-15\n",
        "<img src=x>",
        12345,
        "",
    ],
)
def test_invalid_expiration_date_is_ignored(bad_date):
    report = classify(["a/b"], [entry("a/b", PAID, bad_date)])
    assert report.checks[0].status is ModelStatus.OK
    assert report.checks[0].expiration_date is None


def test_usable_drops_missing_and_keeps_order():
    catalog = [entry("x/c", PAID), entry("x/a:free"), entry("x/d", PAID, "2027-01-01")]
    report = classify(["x/a:free", "x/b:free", "x/c", "x/d"], catalog)
    assert report.usable == ["x/a:free", "x/c", "x/d"]
    assert [c.model_id for c in report.problems] == ["x/b:free", "x/d"]


def test_describe_mentions_model_and_action():
    report = classify(["gone/model"], filler())
    text = describe(report.checks[0])
    assert "gone/model" in text
    assert "config.yaml" in text


def test_describe_expiring_includes_date():
    report = classify(["a/b"], [entry("a/b", PAID, "2027-01-15")])
    assert "2027-01-15" in describe(report.checks[0])


# --- fetch_catalog ----------------------------------------------------------


def fake_response(body, url=CATALOG_URL):
    response = MagicMock()
    response.read.side_effect = lambda n=-1: body if n < 0 else body[:n]
    response.geturl.return_value = url
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def catalog_body(entries):
    return json.dumps({"data": entries}).encode()


URLOPEN = "feedscribe.llm.catalog.urllib.request.urlopen"


def test_fetch_success():
    entries = filler()
    with patch(URLOPEN, return_value=fake_response(catalog_body(entries))):
        assert fetch_catalog() == entries


def test_fetch_sends_no_credentials_and_uses_timeout():
    with patch(URLOPEN, return_value=fake_response(catalog_body(filler()))) as mock_open:
        fetch_catalog()

    request = mock_open.call_args[0][0]
    assert request.full_url == CATALOG_URL
    assert CATALOG_URL.startswith("https://")
    assert request.get_header("Authorization") is None
    assert "key" not in request.full_url
    assert 0 < mock_open.call_args.kwargs["timeout"] <= 10


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("timed out"),
        urllib.error.URLError("unreachable"),
        urllib.error.HTTPError(CATALOG_URL, 500, "boom", {}, None),
        OSError("reset"),
    ],
)
def test_fetch_network_errors_return_none(error):
    with patch(URLOPEN, side_effect=error):
        assert fetch_catalog() is None


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"models": []}',
        b'{"data": "nope"}',
        b"[1, 2, 3]",
        b"\xff\xfe",
        b"[" * 100_000 + b"]" * 100_000,
    ],
)
def test_fetch_bad_payload_returns_none(body):
    with patch(URLOPEN, return_value=fake_response(body)):
        assert fetch_catalog() is None


def test_fetch_too_few_entries_returns_none():
    body = catalog_body(filler(MIN_CATALOG_ENTRIES - 1))
    with patch(URLOPEN, return_value=fake_response(body)):
        assert fetch_catalog() is None


def test_fetch_skips_malformed_entries_before_counting():
    entries = filler(MIN_CATALOG_ENTRIES - 1) + ["junk", {"id": 5}, {"no_id": True}]
    with patch(URLOPEN, return_value=fake_response(catalog_body(entries))):
        assert fetch_catalog() is None


def test_fetch_oversized_body_returns_none():
    body = b" " * (MAX_CATALOG_BYTES + 1)
    response = fake_response(body)
    with patch(URLOPEN, return_value=response):
        assert fetch_catalog() is None
    response.read.assert_called_once_with(MAX_CATALOG_BYTES + 1)


@pytest.mark.parametrize(
    "final_url",
    [
        "http://openrouter.ai/api/v1/models",
        "https://evil.example/api/v1/models",
        "https://openrouter.ai.evil.example/api/v1/models",
    ],
)
def test_fetch_redirect_off_origin_returns_none(final_url):
    with patch(URLOPEN, return_value=fake_response(catalog_body(filler()), url=final_url)):
        assert fetch_catalog() is None
