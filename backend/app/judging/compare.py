from typing import Literal

from app.sandbox.base import RunResult

Verdict = Literal["OK", "WA", "TLE", "MLE", "RE", "CE", "OLE", "IE"]

_VERDICT_BY_STATUS: dict[str, Verdict] = {
    "tle": "TLE",
    "mle": "MLE",
    "re": "RE",
    "ce": "CE",
    "ole": "OLE",
    "internal": "IE",
}


def outputs_match(expected: str, actual: str) -> bool:
    """Compare token by token: extra spaces and line breaks do not matter."""
    return expected.split() == actual.split()


def verdict_for(result: RunResult, expected: str) -> Verdict:
    if result.status == "ok":
        return "OK" if outputs_match(expected, result.stdout) else "WA"
    return _VERDICT_BY_STATUS[result.status]
