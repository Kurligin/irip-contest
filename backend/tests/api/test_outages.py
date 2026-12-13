"""A dependency is down: what the person reads and what stays in the database.
GigaChat, Jobe and Moodle fail at the network level, the code between is real."""

import asyncio
import re
from collections.abc import Iterator
from typing import Any
from unittest import mock

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from openai.types.chat import ChatCompletion
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import languages, teacher
from app.config import get_settings
from app.judging.examples import run_check
from app.judging.judge import invalidate_task_runs
from app.llm import GIGACHAT_OAUTH_URL, GigaChatClient, OpenAIClient
from app.models import (
    BatchRun,
    ExampleCheck,
    Grade,
    GroupSettings,
    Membership,
    Submission,
)
from app.queue import run_once
from app.sandbox.jobe import JobeSandbox
from tests.api import test_materials, test_teacher
from tests.api.test_teacher import Holder, World, login
from tests.test_taskgen import draft
from tests.test_testgen import FakeLLM

world = test_teacher.world
fakes = test_teacher.fakes
client = test_materials.client
with_moodle = test_materials.with_moodle

JOBE = "http://jobe.test"
GIGA = "https://giga.test/v1"
WS = f"{test_materials.MOODLE}/webservice/rest/server.php"

# what a person must never read: exception names, HTTP codes, tracebacks, English
TECHNICAL = re.compile(
    r"Error|Exception|Traceback|HTTP|https?:|\b[45]\d\d\b|[a-z]+_[a-z]+|failed|line \d",
)


def plain(text: str) -> str:
    assert text and not TECHNICAL.search(text), text
    assert re.search("[а-я]", text), text
    return text


def down(kind: str) -> dict[str, Any]:
    return {
        "refused": {"side_effect": httpx.ConnectError("refused")},
        "timeout": {"side_effect": httpx.ReadTimeout("slow")},
        "502": {"return_value": httpx.Response(502, text="<html>Bad Gateway</html>")},
        "garbage": {"return_value": httpx.Response(200, text="<html>oops</html>")},
        "list": {"return_value": httpx.Response(200, json=[])},
    }[kind]


OUTAGES = ["refused", "timeout", "502", "garbage"]


@pytest.fixture
def net() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def gigachat(net: respx.MockRouter, answer: dict[str, Any]) -> GigaChatClient:
    net.post(GIGACHAT_OAUTH_URL).respond(
        json={"access_token": "t", "expires_at": 9_999_999_999_000}
    )
    net.post(f"{GIGA}/chat/completions").mock(**answer)
    ca = get_settings().gigachat_ca_file
    return GigaChatClient("key", "SCOPE", "GigaChat", GIGA, ca)


def said(text: str) -> dict[str, Any]:
    body = {"choices": [{"message": {"content": text}}]}
    return {"return_value": httpx.Response(200, json=body)}


# --- GigaChat -----------------------------------------------------------------


@pytest.mark.parametrize("kind", [*OUTAGES, "list"])
@pytest.mark.parametrize("what", ["tests", "reference"])
def test_model_down_keeps_tests_and_reference(
    client: TestClient,
    world: World,
    session: Session,
    fakes: type[Holder],
    net: respx.MockRouter,
    kind: str,
    what: str,
) -> None:
    before = [(t.id, t.expected) for t in world.task.tests]
    fakes.llm = gigachat(net, down(kind))
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tasks/{world.task.id}/{what}/generate")
    assert r.status_code == 503
    assert plain(r.json()["detail"]) == "Нейросеть недоступна, повторите позже"
    session.expire_all()
    assert [(t.id, t.expected) for t in world.task.tests] == before
    assert world.task.reference_source == test_teacher.REF


def test_model_talks_nonsense_keeps_the_tests(
    client: TestClient,
    world: World,
    session: Session,
    fakes: type[Holder],
    net: respx.MockRouter,
) -> None:
    fakes.llm = gigachat(net, said("Извините, я не могу помочь"))
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate")
    assert r.status_code == 503
    assert plain(r.json()["detail"]) == "Нейросеть не вернула тесты, попробуйте ещё раз"
    session.expire_all()
    assert len(world.task.tests) == 3


@pytest.mark.parametrize("choices", [None, []])
def test_openai_answer_without_choices_is_unavailable(
    client: TestClient,
    world: World,
    fakes: type[Holder],
    monkeypatch: pytest.MonkeyPatch,
    choices: list | None,
) -> None:
    fakes.llm = OpenAIClient("https://llm.test/v1", "key", "model")
    answer = ChatCompletion.model_construct(choices=choices)
    completions = fakes.llm._client.chat.completions
    monkeypatch.setattr(completions, "create", mock.AsyncMock(return_value=answer))
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate")
    assert r.status_code == 503
    assert r.json()["detail"] == "Нейросеть недоступна, повторите позже"


def test_no_key_says_so(
    client: TestClient, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    del client.app.dependency_overrides[teacher.llm_dep]  # type: ignore[attr-defined]
    monkeypatch.setattr(get_settings(), "llm_provider", "gigachat")
    monkeypatch.setattr(get_settings(), "gigachat_auth_key", "")
    login(client, world.teacher)
    t, p = world.task.id, world.practice.id
    for url in (
        f"tasks/{t}/tests/generate",
        f"tasks/{t}/reference/generate",
        f"practices/{p}/generate",
    ):
        r = client.post(f"/api/teacher/{url}", json={"prompt": "сумма чисел"})
        assert (r.status_code, r.json()["detail"]) == (503, "Нейросеть не настроена")


def test_reference_failing_the_examples_is_told_without_its_output(
    client: TestClient, world: World, fakes: type[Holder], net: respx.MockRouter
) -> None:
    """The traceback of the model's code is for the model, not for the teacher."""
    net.post(f"{JOBE}{RUNS}").respond(
        json={
            "outcome": 12,
            "stdout": "",
            "stderr": "Traceback (most recent call last):\nNameError: x",
            "cmpinfo": "",
        }
    )
    fakes.sandbox = JobeSandbox(JOBE)
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tasks/{world.task.id}/reference/generate")
    assert r.status_code == 422
    assert plain(r.json()["detail"]) == (
        "Решение нейросети не проходит примеры: 1. Попробуйте ещё раз"
    )


def _drafts(client: TestClient, world: World) -> dict[str, Any]:
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/generate"
    r = client.post(url, json={"prompt": "сумма чисел"})
    assert r.status_code == 202
    return client.get(f"/api/teacher/generation/{r.json()['id']}").json()


@pytest.mark.parametrize("kind", [*OUTAGES, "list"])
def test_draft_generation_with_the_model_down(
    client: TestClient,
    world: World,
    fakes: type[Holder],
    net: respx.MockRouter,
    kind: str,
) -> None:
    fakes.llm = gigachat(net, down(kind))
    job = _drafts(client, world)
    assert job["status"] == "failed" and job["task_ids"] == []
    assert plain(job["error"]) == "Нейросеть недоступна, попробуйте позже"
    # nothing holds the next try
    assert _drafts(client, world)["id"] != job["id"]


def test_draft_generation_with_a_nonsense_answer(
    client: TestClient, world: World, fakes: type[Holder], net: respx.MockRouter
) -> None:
    fakes.llm = gigachat(net, said("Вот ваша задача: {сумма"))
    job = _drafts(client, world)
    assert job["status"] == "done" and job["stage"] == "Задачи не получились"
    [reason] = job["skipped"]
    assert plain(reason) == "задача 1: нейросеть ответила не по форме"


# --- Jobe ---------------------------------------------------------------------

RUNS = "/jobe/index.php/restapi/runs"


def jobe(net: respx.MockRouter, kind: str) -> JobeSandbox:
    net.route(host="jobe.test").mock(**down(kind))
    return JobeSandbox(JOBE)


@pytest.mark.parametrize("kind", OUTAGES)
def test_work_is_accepted_and_kept_with_jobe_down(
    client: TestClient,
    world: World,
    session: Session,
    net: respx.MockRouter,
    kind: str,
) -> None:
    sandbox = jobe(net, kind)
    client.app.dependency_overrides[languages.sandbox_dep] = (  # type: ignore[attr-defined]
        lambda: sandbox
    )
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    r = client.post(url, json={"lang": "python", "source": "print(3)"})
    assert r.status_code == 201
    check = session.get(ExampleCheck, r.json()["id"])
    if check is None:  # the world's example is not marked valid
        check = ExampleCheck(submission_id=r.json()["id"], status="running")
        session.add(check)
        session.commit()
    asyncio.run(run_check(session, sandbox, check))
    item = client.get(url).json()["submissions"][0]
    assert item["examples"]["text"] == "Проверка примеров недоступна"
    assert item["status_text"] == "Ожидает проверки"
    saved = session.get(Submission, r.json()["id"])
    assert saved is not None and saved.source == "print(3)"


@pytest.mark.parametrize("kind", OUTAGES)
def test_reference_is_not_lost_silently_with_jobe_down(
    client: TestClient,
    world: World,
    session: Session,
    fakes: type[Holder],
    net: respx.MockRouter,
    kind: str,
) -> None:
    before = [(t.id, t.expected) for t in world.task.tests]
    fakes.sandbox = jobe(net, kind)
    login(client, world.teacher)
    base = f"/api/teacher/tasks/{world.task.id}"
    body = {"lang": "python", "source": "print(4)"}
    for r in (
        client.put(f"{base}/reference", json=body),
        client.post(f"{base}/reference/generate"),
    ):
        assert r.status_code == 503
        assert plain(r.json()["detail"]) == "Песочница недоступна, повторите позже"
    session.expire_all()
    assert world.task.reference_source == test_teacher.REF
    assert [(t.id, t.expected) for t in world.task.tests] == before


def test_draft_generation_with_jobe_down(
    client: TestClient, world: World, fakes: type[Holder], net: respx.MockRouter
) -> None:
    fakes.llm = FakeLLM(json_answers=(draft(),))
    fakes.sandbox = jobe(net, "refused")
    job = _drafts(client, world)
    assert job["status"] == "failed"
    assert plain(job["error"]) == "Песочница недоступна, попробуйте позже"


@pytest.mark.parametrize("kind", OUTAGES)
def test_batch_with_jobe_down_keeps_the_scores(
    client: TestClient,
    world: World,
    session: Session,
    net: respx.MockRouter,
    kind: str,
) -> None:
    score = {str(world.task.id): 4.0}
    session.add(
        Grade(
            user_id=world.student.id,
            practice_id=world.practice.id,
            task_scores=score,
            prelim_score=4.0,
        )
    )
    invalidate_task_runs(session, world.task.id)
    session.commit()
    login(client, world.teacher)
    p, g = world.practice.id, world.group.id
    url = f"/api/teacher/practices/{p}"
    first = client.post(f"{url}/groups/{g}/run").json()
    assert asyncio.run(run_once(session, jobe(net, kind)))
    [run] = client.get(f"{url}/runs").json()
    assert run["status"] == "failed"
    assert plain(run["error"]).startswith("ошибок песочницы: ")
    mine = select(Grade).where(Grade.user_id == world.student.id)
    grade = session.scalars(mine).one()
    assert (grade.task_scores, grade.prelim_score) == (score, 4.0)
    # the next run is a new one
    assert client.post(f"{url}/groups/{g}/run").json()["id"] != first["id"]


# --- Moodle -------------------------------------------------------------------


@pytest.mark.parametrize("kind", OUTAGES)
def test_group_sync_with_moodle_down_keeps_the_groups(
    client: TestClient,
    world: World,
    session: Session,
    with_moodle: None,
    net: respx.MockRouter,
    kind: str,
) -> None:
    net.post(WS).mock(**down(kind))
    session.add(GroupSettings(practice_id=world.practice.id, group_id=world.group.id))
    session.commit()
    members = len(session.scalars(select(Membership)).all())
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups"
    before = client.get(url).json()
    r = client.post(f"{url}/sync")
    assert r.status_code == 503
    assert (
        plain(r.json()["detail"])
        == "Не удалось получить группы из СДО, повторите позже"
    )
    assert client.get(url).json() == before
    assert len(session.scalars(select(Membership)).all()) == members > 0


@pytest.mark.parametrize("kind", OUTAGES)
def test_tree_with_moodle_down(
    client: TestClient,
    world: World,
    with_moodle: None,
    net: respx.MockRouter,
    kind: str,
) -> None:
    net.post(WS).mock(**down(kind))
    login(client, world.teacher)
    r = client.get(f"/api/teacher/practices/{world.practice.id}/materials/tree")
    assert r.status_code == 200 and r.json()["nodes"] == []
    plain(r.json()["reason"])


def test_failed_batch_tells_no_exception(
    world: World, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import queue

    async def broken(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(queue, "process_batch", broken)
    queue.schedule_batch(session, world.practice.id, world.group.id, None)
    session.commit()
    asyncio.run(run_once(session, JobeSandbox(JOBE)))
    batch = session.scalars(select(BatchRun)).one()
    assert batch.status == "failed"
    assert plain(batch.error or "") == "прогон прервался, запустите ещё раз"
