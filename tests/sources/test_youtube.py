import pytest
from unittest.mock import MagicMock, patch
from feedscribe.sources.youtube import YouTubeSource, _parse_duration_seconds, PLAYLIST_FETCH_LIMIT
from feedscribe.config import ChannelConfig


@pytest.fixture
def channel_cfg():
    return ChannelConfig(
        url="https://www.youtube.com/@testchannel/videos",
        name="test_channel",
        type="youtube",
    )


@pytest.fixture
def source():
    return YouTubeSource(api_key="test-key")


def _make_playlist_items():
    return {
        "items": [
            {
                "snippet": {
                    "title": title,
                    "publishedAt": published_at,
                    "resourceId": {"videoId": video_id},
                }
            }
            for video_id, title, published_at in [
                ("abc12345678", "Test Episode One", "2026-06-19T10:00:00Z"),
                ("def45678901", "Test Episode Two", "2026-06-18T10:00:00Z"),
                ("ghi78901234", "Test Episode Three", "2026-06-17T10:00:00Z"),
            ]
        ]
    }


def _make_content_details(durations: dict) -> dict:
    return {
        "items": [
            {"id": video_id, "contentDetails": {"duration": duration}}
            for video_id, duration in durations.items()
        ]
    }


_LONG_FORM_DURATIONS = {
    "abc12345678": "PT5M0S",
    "def45678901": "PT5M0S",
    "ghi78901234": "PT5M0S",
}


def test_fetch_recent_returns_content_items(source, channel_cfg):
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(_LONG_FORM_DURATIONS)],
         ) as mock_api_get:
        items = source.fetch_recent(channel_cfg, max_items=5)

    mock_api_get.assert_any_call(
        "playlistItems", {"part": "snippet", "playlistId": "UUtest123", "maxResults": PLAYLIST_FETCH_LIMIT}
    )
    assert len(items) == 3
    assert items[0].id == "abc12345678"
    assert items[0].title == "Test Episode One"
    assert items[0].channel == "test_channel"
    assert items[0].source == "youtube"
    assert items[0].url == "https://www.youtube.com/watch?v=abc12345678"


def test_fetch_recent_requests_full_playlist_page_regardless_of_max_items(source, channel_cfg):
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(_LONG_FORM_DURATIONS)],
         ) as mock_api_get:
        source.fetch_recent(channel_cfg, max_items=2)

    mock_api_get.assert_any_call(
        "playlistItems", {"part": "snippet", "playlistId": "UUtest123", "maxResults": PLAYLIST_FETCH_LIMIT}
    )


def test_fetch_recent_truncates_result_to_max_items(source, channel_cfg):
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(_LONG_FORM_DURATIONS)],
         ):
        items = source.fetch_recent(channel_cfg, max_items=2)

    assert len(items) == 2
    assert [item.id for item in items] == ["abc12345678", "def45678901"]


def test_fetch_recent_filters_out_shorts(source, channel_cfg):
    durations = {
        "abc12345678": "PT45S",  # Short - excluded
        "def45678901": "PT5M0S",  # long-form - kept
        "ghi78901234": "PT45S",  # Short - excluded
    }
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(durations)],
         ):
        items = source.fetch_recent(channel_cfg, max_items=5)

    assert [item.id for item in items] == ["def45678901"]


def test_fetch_recent_excludes_video_at_exact_shorts_boundary(source, channel_cfg):
    durations = {**_LONG_FORM_DURATIONS, "abc12345678": "PT3M0S"}
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(durations)],
         ):
        items = source.fetch_recent(channel_cfg, max_items=5)

    assert "abc12345678" not in [item.id for item in items]


def test_fetch_recent_skips_video_missing_from_content_details(source, channel_cfg):
    durations = {k: v for k, v in _LONG_FORM_DURATIONS.items() if k != "abc12345678"}
    with patch.object(source, "_resolve_channel_id", return_value="UCtest123"), \
         patch.object(
             source, "_api_get",
             side_effect=[_make_playlist_items(), _make_content_details(durations)],
         ):
        items = source.fetch_recent(channel_cfg, max_items=5)

    assert "abc12345678" not in [item.id for item in items]
    assert len(items) == 2


def _make_video_snippet(title: str, channel_title: str) -> dict:
    return {"items": [{"snippet": {"title": title, "channelTitle": channel_title}}]}


def test_fetch_by_url_full_url(source):
    with patch.object(
        source, "_api_get", return_value=_make_video_snippet("Why You Should Index", "Rational Reminder")
    ):
        item = source.fetch_by_url("https://www.youtube.com/watch?v=abc12345678")

    assert item.id == "abc12345678"
    assert item.title == "Why You Should Index"
    assert item.channel == "rational_reminder"
    assert item.source == "youtube"
    assert item.url == "https://www.youtube.com/watch?v=abc12345678"


def test_fetch_by_url_bare_id(source):
    with patch.object(source, "_api_get", return_value=_make_video_snippet("Test Title", "Test Channel")):
        item = source.fetch_by_url("abc12345678")

    assert item.id == "abc12345678"
    assert item.channel == "test_channel"


def test_fetch_by_url_short_url(source):
    with patch.object(source, "_api_get", return_value=_make_video_snippet("Test Title", "Test Channel")):
        item = source.fetch_by_url("https://youtu.be/abc12345678")

    assert item.id == "abc12345678"


def test_resolve_channel_id_from_channel_url(source):
    with patch.object(source, "_api_get") as mock_api_get:
        channel_id = source._resolve_channel_id("https://www.youtube.com/channel/UCabc123def456/videos")

    mock_api_get.assert_not_called()
    assert channel_id == "UCabc123def456"


def test_resolve_channel_id_from_handle_url(source):
    with patch.object(source, "_api_get", return_value={"items": [{"id": "UCtest123"}]}) as mock_api_get:
        channel_id = source._resolve_channel_id("https://www.youtube.com/@testchannel/videos")

    mock_api_get.assert_called_once_with("channels", {"part": "id", "forHandle": "@testchannel"})
    assert channel_id == "UCtest123"


@pytest.mark.parametrize(
    "duration,expected_seconds",
    [
        ("PT45S", 45),
        ("PT3M1S", 181),
        ("PT3M", 180),
        ("PT1H2M3S", 3723),
    ],
)
def test_parse_duration_seconds(duration, expected_seconds):
    assert _parse_duration_seconds(duration) == expected_seconds


def test_parse_duration_seconds_rejects_invalid_string():
    with pytest.raises(ValueError):
        _parse_duration_seconds("not-a-duration")


def test_api_calls_use_bounded_timeout():
    from feedscribe.sources import youtube as yt

    response = MagicMock()
    response.read.return_value = b'{"items": [{"id": "UCabc"}]}'
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    with patch.object(yt.urllib.request, "urlopen", return_value=response) as mock_open:
        yt.YouTubeSource(api_key="k")._api_get("channels", {"part": "id"})

    timeout = mock_open.call_args.kwargs.get("timeout")
    assert timeout is not None and 0 < timeout <= 30


def test_http_error_message_does_not_leak_api_key():
    import io
    import urllib.error

    from feedscribe.sources import youtube as yt

    def raise_http_error(url, **kwargs):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(b"quota exceeded"))

    with patch.object(yt.urllib.request, "urlopen", side_effect=raise_http_error):
        with pytest.raises(RuntimeError) as excinfo:
            yt.YouTubeSource(api_key="super-secret-key")._api_get("channels", {"part": "id"})

    assert "super-secret-key" not in str(excinfo.value)
