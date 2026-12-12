"""FeedScribe CLI entry point."""

import os

import click
from dotenv import load_dotenv
from youtube_transcript_api.proxies import WebshareProxyConfig

from feedscribe.annotations import emit_warning
from feedscribe.config import AppConfig, load_config
from feedscribe.llm.catalog import ModelStatus, classify, describe, fetch_catalog
from feedscribe.llm.openrouter import OpenRouterProvider
from feedscribe.notifiers.email import EmailNotifier
from feedscribe.pipeline import Pipeline
from feedscribe.sources.youtube import YouTubeSource
from feedscribe.state import JsonStateStore
from feedscribe.transcripts.youtube import YouTubeTranscriber


def _check_models(models: list[str]) -> tuple[list[str], list[str]]:
    """Check the configured models against OpenRouter's catalog.

    Returns the models to use (missing ones removed) and one message per problem.
    If the catalog can't be fetched or trusted, returns the configured list unchanged.
    """
    catalog = fetch_catalog()
    if catalog is None:
        click.echo(
            "Model check skipped: could not fetch the OpenRouter model catalog. "
            "Using llm.models as configured."
        )
        return models, []

    report = classify(models, catalog)
    messages = [describe(check) for check in report.problems]
    for message in messages:
        emit_warning(message)
    if not report.usable:
        raise click.ClickException(
            "None of the configured models exist on OpenRouter: "
            + ", ".join(models)
            + ". Update llm.models in config.yaml."
        )
    return report.usable, messages


def _build_notifier() -> EmailNotifier:
    return EmailNotifier(
        api_key=os.environ["RESEND_API_KEY"],
        from_email=os.environ["RESEND_FROM_EMAIL"],
        to_email=os.environ["RESEND_TO_EMAIL"],
    )


def _send_model_alert(messages: list[str]) -> None:
    try:
        _build_notifier().send_alert(messages)
    except Exception as e:  # an alert must never stop notes being processed
        emit_warning(f"Could not send the model alert email ({type(e).__name__}).")


def _build_pipeline(config_path: str = "config.yaml") -> tuple[Pipeline, AppConfig, list[str]]:
    """Build the pipeline. Also returns the model-check problem messages, if any."""
    load_dotenv()
    config = load_config(config_path)
    models, model_problems = _check_models(config.llm.models)
    state = JsonStateStore(config.state.path)
    source = YouTubeSource(api_key=os.environ["YOUTUBE_API_KEY"])

    proxy_username = os.environ.get("WEBSHARE_PROXY_USERNAME")
    proxy_password = os.environ.get("WEBSHARE_PROXY_PASSWORD")
    proxy_config = (
        WebshareProxyConfig(proxy_username=proxy_username, proxy_password=proxy_password)
        if proxy_username and proxy_password
        else None
    )
    transcriber = YouTubeTranscriber(proxy_config=proxy_config)

    llm = OpenRouterProvider(
        api_key=os.environ["OPENROUTER_API_KEY"],
        models=models,
    )
    notifier = _build_notifier()
    return Pipeline(source, transcriber, llm, notifier, state), config, model_problems


@click.group()
def cli() -> None:
    """FeedScribe: Monitor YouTube channels and generate AI-powered notes."""
    pass


@cli.command()
@click.option("--config", "config_path", default="config.yaml", show_default=True)
def poll(config_path: str) -> None:
    """Check all configured channels and process new videos."""
    pipeline, config, model_problems = _build_pipeline(config_path)
    if model_problems:
        _send_model_alert(model_problems)
    processed = pipeline.poll(config)
    if processed:
        click.echo(f"Processed {len(processed)} video(s): {', '.join(processed)}")
    else:
        click.echo("No new videos found.")


@cli.command()
@click.argument("url")
@click.option("--force", is_flag=True, default=False, help="Reprocess even if already seen.")
@click.option("--config", "config_path", default="config.yaml", show_default=True)
def process(url: str, force: bool, config_path: str) -> None:
    """Process a specific YouTube video by URL or ID."""
    pipeline, _, _ = _build_pipeline(config_path)
    success = pipeline.process_url(url, force=force)
    if success:
        click.echo(f"Processed: {url}")
    else:
        click.echo("Already processed. Use --force to reprocess.")


@cli.command("check-models")
@click.option("--config", "config_path", default="config.yaml", show_default=True)
def check_models(config_path: str) -> None:
    """Check llm.models against OpenRouter's model catalog. Needs no API keys."""
    config = load_config(config_path)
    catalog = fetch_catalog()
    if catalog is None:
        click.echo("Could not fetch the OpenRouter model catalog; the check did not run.", err=True)
        raise SystemExit(1)

    report = classify(config.llm.models, catalog)
    for check in report.checks:
        click.echo(f"{check.status.value:<15} {check.model_id}")
    for check in report.problems:
        emit_warning(describe(check))
    if any(check.status is ModelStatus.MISSING for check in report.checks):
        raise SystemExit(1)


if __name__ == "__main__":
    cli()
