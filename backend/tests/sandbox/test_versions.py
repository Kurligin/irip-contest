import pytest

from app.sandbox.versions import clear_cache, language_versions


class FakeSandbox:
    name = "fake"

    def __init__(self, replies: list[dict[str, str]]) -> None:
        self.replies = replies
        self.calls = 0

    async def versions(self) -> dict[str, str]:
        self.calls += 1
        return self.replies[min(self.calls, len(self.replies)) - 1]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def fresh_cache() -> None:
    clear_cache()


@pytest.mark.anyio
async def test_cached_within_ttl() -> None:
    sandbox = FakeSandbox([{"python": "Python (3.8.1)"}])
    clock = Clock()
    assert await language_versions(sandbox, now=clock) == {"python": "Python (3.8.1)"}
    clock.now += 3599
    assert await language_versions(sandbox, now=clock) == {"python": "Python (3.8.1)"}
    assert sandbox.calls == 1


@pytest.mark.anyio
async def test_refetched_after_ttl() -> None:
    sandbox = FakeSandbox([{"python": "Python (3.8.1)"}, {"python": "Python (3.14.4)"}])
    clock = Clock()
    await language_versions(sandbox, now=clock)
    clock.now += 3601
    assert await language_versions(sandbox, now=clock) == {"python": "Python (3.14.4)"}
    assert sandbox.calls == 2


@pytest.mark.anyio
async def test_empty_answer_is_kept_for_a_minute() -> None:
    # the sandbox is down: do not make every request wait for its timeout
    sandbox = FakeSandbox([{}, {"cpp": "C++ (GCC 9.2.0)"}])
    clock = Clock()
    assert await language_versions(sandbox, now=clock) == {}
    clock.now += 59
    assert await language_versions(sandbox, now=clock) == {}
    assert sandbox.calls == 1
    clock.now += 2
    assert await language_versions(sandbox, now=clock) == {"cpp": "C++ (GCC 9.2.0)"}
    assert sandbox.calls == 2
