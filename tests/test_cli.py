"""Tests for the FeedScribe CLI."""

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from feedscribe.cli import cli


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def mock_pipeline():
    pipeline = MagicMock()
    pipeline.poll.return_value = []
    pipeline.process_url.return_value = True
    return pipeline


def test_poll_calls_pipeline_poll(runner, mock_pipeline):
    """feedscribe poll calls pipeline.poll()."""
    with patch("feedscribe.cli._build_pipeline", return_value=(mock_pipeline, MagicMock(), [])) as mock_build:
        result = runner.invoke(cli, ["poll"])

    assert result.exit_code == 0
    mock_pipeline.poll.assert_called_once()


def test_process_url_calls_pipeline_process_url(runner, mock_pipeline):
    """feedscribe process <url> calls pipeline.process_url(url, force=False)."""
    url = "https://youtube.com/watch?v=abc123"
    with patch("feedscribe.cli._build_pipeline", return_value=(mock_pipeline, MagicMock(), [])):
        result = runner.invoke(cli, ["process", url])

    assert result.exit_code == 0
    mock_pipeline.process_url.assert_called_once_with(url, force=False)


def test_process_url_with_force_flag(runner, mock_pipeline):
    """feedscribe process <url> --force calls pipeline.process_url(url, force=True)."""
    url = "https://youtube.com/watch?v=abc123"
    with patch("feedscribe.cli._build_pipeline", return_value=(mock_pipeline, MagicMock(), [])):
        result = runner.invoke(cli, ["process", url, "--force"])

    assert result.exit_code == 0
    mock_pipeline.process_url.assert_called_once_with(url, force=True)


# --- model catalog check wiring -------------------------------------------------

from feedscribe.llm.catalog import MIN_CATALOG_ENTRIES  # noqa: E402

CONFIG_YAML = """\
channels:
  - url: https://www.youtube.com/@example/videos
    name: example
llm:
  models:
    - alive/one:free
    - dead/two:free
    - alive/three
"""

ENV = {
    "OPENROUTER_API_KEY": "or-key",
    "RESEND_API_KEY": "re-key",
    "RESEND_FROM_EMAIL": "from@example.com",
    "RESEND_TO_EMAIL": "to@example.com",
    "YOUTUBE_API_KEY": "yt-key",
}


def catalog(*ids):
    filler = [{"id": f"filler/{i}", "pricing": {"prompt": "1", "completion": "1"}} for i in range(MIN_CATALOG_ENTRIES)]
    return filler + [{"id": i, "pricing": {"prompt": "0", "completion": "0"}} for i in ids]


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(CONFIG_YAML)
    return str(path)


@pytest.fixture
def collaborators(monkeypatch):
    """Patch every external collaborator built by _build_pipeline."""
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    with (
        patch("feedscribe.cli.load_dotenv"),
        patch("feedscribe.cli.YouTubeSource"),
        patch("feedscribe.cli.YouTubeTranscriber"),
        patch("feedscribe.cli.JsonStateStore"),
        patch("feedscribe.cli.OpenRouterProvider") as provider,
        patch("feedscribe.cli.EmailNotifier") as notifier,
        patch("feedscribe.cli.Pipeline") as pipeline,
    ):
        pipeline.return_value.poll.return_value = []
        pipeline.return_value.process_url.return_value = True
        yield {"provider": provider, "notifier": notifier, "pipeline": pipeline}


def test_poll_filters_missing_model_warns_and_alerts(runner, config_file, collaborators):
    with patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "alive/three")):
        result = runner.invoke(cli, ["poll", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert collaborators["provider"].call_args.kwargs["models"] == ["alive/one:free", "alive/three"]
    assert "::warning title=FeedScribe model check::Model dead/two:free" in result.output
    alert = collaborators["notifier"].return_value.send_alert
    alert.assert_called_once()
    assert "dead/two:free" in alert.call_args[0][0][0]
    collaborators["pipeline"].return_value.poll.assert_called_once()


def test_process_warns_but_does_not_email(runner, config_file, collaborators):
    with patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "alive/three")):
        result = runner.invoke(cli, ["process", "abc123def45", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert "::warning" in result.output
    collaborators["notifier"].return_value.send_alert.assert_not_called()


def test_all_models_missing_stops_before_processing(runner, config_file, collaborators):
    with patch("feedscribe.cli.fetch_catalog", return_value=catalog()):
        result = runner.invoke(cli, ["poll", "--config", config_file])

    assert result.exit_code != 0
    for model in ("alive/one:free", "dead/two:free", "alive/three"):
        assert model in result.output
    collaborators["pipeline"].return_value.poll.assert_not_called()


def test_catalog_unavailable_fails_open(runner, config_file, collaborators):
    with patch("feedscribe.cli.fetch_catalog", return_value=None):
        result = runner.invoke(cli, ["poll", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert collaborators["provider"].call_args.kwargs["models"] == [
        "alive/one:free",
        "dead/two:free",
        "alive/three",
    ]
    assert "::warning" not in result.output
    collaborators["notifier"].return_value.send_alert.assert_not_called()


def test_healthy_models_no_warning_no_alert(runner, config_file, collaborators):
    with patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "dead/two:free", "alive/three")):
        result = runner.invoke(cli, ["poll", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert "::warning" not in result.output
    collaborators["notifier"].return_value.send_alert.assert_not_called()


def test_alert_failure_does_not_block_poll(runner, config_file, collaborators):
    collaborators["notifier"].return_value.send_alert.side_effect = RuntimeError("resend down")
    with patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "alive/three")):
        result = runner.invoke(cli, ["poll", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert "Could not send the model alert email" in result.output
    collaborators["pipeline"].return_value.poll.assert_called_once()


# --- check-models ---------------------------------------------------------------


@pytest.fixture
def no_secrets(monkeypatch):
    for key in ENV:
        monkeypatch.delenv(key, raising=False)


def test_check_models_all_ok(runner, config_file, no_secrets):
    with (
        patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "dead/two:free", "alive/three")),
        patch("feedscribe.cli.EmailNotifier") as notifier,
    ):
        result = runner.invoke(cli, ["check-models", "--config", config_file])

    assert result.exit_code == 0, result.output
    assert result.output.count("ok") >= 3
    notifier.assert_not_called()


def test_check_models_missing_exits_1(runner, config_file, no_secrets):
    with (
        patch("feedscribe.cli.fetch_catalog", return_value=catalog("alive/one:free", "alive/three")),
        patch("feedscribe.cli.EmailNotifier") as notifier,
    ):
        result = runner.invoke(cli, ["check-models", "--config", config_file])

    assert result.exit_code == 1
    assert "missing" in result.output
    assert "dead/two:free" in result.output
    notifier.assert_not_called()


def test_check_models_catalog_unreachable_exits_1(runner, config_file, no_secrets):
    with patch("feedscribe.cli.fetch_catalog", return_value=None):
        result = runner.invoke(cli, ["check-models", "--config", config_file])

    assert result.exit_code == 1
    assert "did not run" in result.output
