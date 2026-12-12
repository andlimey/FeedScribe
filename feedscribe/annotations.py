"""GitHub Actions workflow-command output.

Messages may contain text derived from remote data, so they are escaped per GitHub's
workflow-command rules: without this, an embedded newline could start a new command
(e.g. `::add-mask::` or `::error::`) on its own line.
"""

import click

_TITLE = "FeedScribe model check"


def escape_data(message: str) -> str:
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def emit_warning(message: str) -> None:
    click.echo(f"::warning title={_TITLE}::{escape_data(message)}")
