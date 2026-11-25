from app.judging.compare import outputs_match, verdict_for
from app.sandbox.base import RunResult


def _run(status: str, stdout: str = "") -> RunResult:
    return RunResult(
        status=status,  # type: ignore[arg-type]
        stdout=stdout,
        stderr="",
        compile_output="",
        time_ms=10,
        memory_kb=1024,
        wall_ms=20,
    )


def test_crlf_and_trailing_spaces() -> None:
    assert outputs_match("1 2\n3\n", "1 2  \r\n3\r\n\r\n") is True


def test_different_numbers() -> None:
    assert outputs_match("1 2", "1 3") is False


def test_empty_expected_empty_actual() -> None:
    assert outputs_match("", "\n") is True


def test_verdict_mapping() -> None:
    assert verdict_for(_run("ok", "42\n"), "42") == "OK"
    assert verdict_for(_run("ok", "41\n"), "42") == "WA"
    assert verdict_for(_run("tle"), "42") == "TLE"
    assert verdict_for(_run("mle"), "42") == "MLE"
    assert verdict_for(_run("re"), "42") == "RE"
    assert verdict_for(_run("ce"), "42") == "CE"
    assert verdict_for(_run("ole"), "42") == "OLE"
    assert verdict_for(_run("internal"), "42") == "IE"
