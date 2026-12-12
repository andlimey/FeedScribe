from feedscribe.annotations import emit_warning, escape_data


def test_escape_data_encodes_percent_and_newlines():
    assert escape_data("100%\r\nnext") == "100%25%0D%0Anext"


def test_escape_percent_first_so_existing_escapes_are_not_decoded():
    assert escape_data("%0A") == "%250A"


def test_emit_warning_format(capsys):
    emit_warning("Model x/y is gone.")
    out = capsys.readouterr().out
    assert out == "::warning title=FeedScribe model check::Model x/y is gone.\n"


def test_injection_stays_on_one_line(capsys):
    emit_warning("bad\n::error::pwned\r\n::add-mask::secret")
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("::warning ")
    assert "\n::error::" not in out
