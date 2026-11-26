"""Seed the demo Moodle course through the `irip-admin` web service.

Creates course `inf-demo`, groups ИКБО-01..03-26, student01..student75 (25 per group)
and teacher1 (editingteacher). Safe to run again: existing objects are reused.

    python3 moodle/seed.py          # reads MOODLE_URL and MOODLE_ADMIN_WS_TOKEN
                                    # from the environment or moodle/.env
"""

from __future__ import annotations

import json
import os
import secrets
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

COURSE_SHORTNAME = "inf-demo"
COURSE_FULLNAME = "Информатика (демо)"
GROUPS = ["ИКБО-01-26", "ИКБО-02-26", "ИКБО-03-26"]
STUDENTS_PER_GROUP = 25
TEACHER = "teacher1"
ROLE_EDITINGTEACHER = 3  # default Moodle role ids
ROLE_STUDENT = 5

FIRST_NAMES = [
    "Алексей",
    "Мария",
    "Дмитрий",
    "Анна",
    "Иван",
    "Елена",
    "Сергей",
    "Ольга",
    "Никита",
    "Дарья",
    "Артём",
    "Полина",
    "Егор",
    "Ксения",
    "Максим",
]
FEMININE_FIRST_NAMES = {"Мария", "Анна", "Елена", "Ольга", "Дарья", "Полина", "Ксения"}
LAST_NAMES = [
    "Иванов",
    "Смирнов",
    "Кузнецов",
    "Попов",
    "Соколов",
    "Лебедев",
    "Козлов",
    "Новиков",
    "Морозов",
    "Волков",
    "Зайцев",
    "Орлов",
    "Белов",
]


def flatten(value: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Encode nested lists/dicts the way Moodle REST expects.

    >>> flatten({"users": [{"username": "a", "id": 1}]})
    [('users[0][username]', 'a'), ('users[0][id]', '1')]
    """
    if isinstance(value, dict):
        items: list[tuple[str, str]] = []
        for key, inner in value.items():
            items += flatten(inner, f"{prefix}[{key}]" if prefix else str(key))
        return items
    if isinstance(value, list):
        return [
            p for i, inner in enumerate(value) for p in flatten(inner, f"{prefix}[{i}]")
        ]
    return [(prefix, str(value))]


def person(n: int) -> tuple[str, str]:
    """Synthetic Russian name, feminine surname for feminine first names.

    >>> person(1)
    ('Мария', 'Новикова')
    >>> person(8)
    ('Никита', 'Соколов')
    """
    first = FIRST_NAMES[n % len(FIRST_NAMES)]
    last = LAST_NAMES[(n * 7) % len(LAST_NAMES)]
    if first in FEMININE_FIRST_NAMES:
        last += "а"
    return first, last


class Moodle:
    def __init__(self, url: str, token: str) -> None:
        self.endpoint = url.rstrip("/") + "/webservice/rest/server.php"
        self.token = token

    def call(self, function: str, **params: Any) -> Any:
        query = [
            ("wstoken", self.token),
            ("wsfunction", function),
            ("moodlewsrestformat", "json"),
            *flatten(params),
        ]
        data = urllib.parse.urlencode(query).encode()
        with urllib.request.urlopen(self.endpoint, data=data, timeout=60) as resp:
            result = json.load(resp)
        if isinstance(result, dict) and "exception" in result:
            raise RuntimeError(
                f"{function}: {result.get('errorcode')}: {result.get('message')}"
            )
        return result


def parse_env(text: str) -> dict[str, str]:
    """Parse a dotenv file: comments, `export ` prefix and quoted values.

    >>> parse_env("# stand\\nexport MOODLE_URL=\\"http://x\\"\\nA = 'b'\\nB=c=d\\n")
    {'MOODLE_URL': 'http://x', 'A': 'b', 'B': 'c=d'}
    """
    env: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.removeprefix("export ").partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        env[key.strip()] = value
    return env


def load_env() -> None:
    # moodle/.env on the laptop, ./.env next to compose.yaml on the stand host.
    here = Path(__file__).resolve().parent
    for env_file in (here / ".env", here.parent / ".env"):
        if not env_file.exists():
            continue
        for key, value in parse_env(env_file.read_text()).items():
            os.environ.setdefault(key, value)


def random_password() -> str:
    # Meets Moodle's default policy; demo users are reached via admin "log in as".
    return "Aa1-" + secrets.token_urlsafe(12)


def ensure_course(m: Moodle) -> int:
    found = m.call(
        "core_course_get_courses_by_field", field="shortname", value=COURSE_SHORTNAME
    )
    if found["courses"]:
        return int(found["courses"][0]["id"])
    created = m.call(
        "core_course_create_courses",
        courses=[
            {
                "fullname": COURSE_FULLNAME,
                "shortname": COURSE_SHORTNAME,
                "categoryid": 1,
            }
        ],
    )
    return int(created[0]["id"])


def ensure_users(m: Moodle, wanted: dict[str, tuple[str, str]]) -> dict[str, int]:
    existing = m.call(
        "core_user_get_users_by_field", field="username", values=list(wanted)
    )
    ids = {u["username"]: int(u["id"]) for u in existing}
    missing = [
        {
            "username": name,
            "password": random_password(),
            "firstname": first,
            "lastname": last,
            "email": f"{name}@example.com",
        }
        for name, (first, last) in wanted.items()
        if name not in ids
    ]
    if missing:
        ids |= {
            u["username"]: int(u["id"])
            for u in m.call("core_user_create_users", users=missing)
        }
    return ids


def ensure_groups(m: Moodle, course_id: int) -> dict[str, int]:
    def current() -> dict[str, int]:
        return {
            g["name"]: int(g["id"])
            for g in m.call("core_group_get_course_groups", courseid=course_id)
        }

    ids = current()
    missing = [
        {"courseid": course_id, "name": n, "description": ""}
        for n in GROUPS
        if n not in ids
    ]
    if missing:
        m.call("core_group_create_groups", groups=missing)
        ids = current()
    return ids


def main() -> None:
    load_env()
    m = Moodle(os.environ["MOODLE_URL"], os.environ["MOODLE_ADMIN_WS_TOKEN"])
    course_id = ensure_course(m)

    students = {
        f"student{n:02d}": person(n)
        for n in range(1, len(GROUPS) * STUDENTS_PER_GROUP + 1)
    }
    users = ensure_users(m, {**students, TEACHER: ("Пётр", "Андреев")})

    # Re-enrolling fails on the welcome message, so enrol only the missing users.
    enrolled = {
        int(u["id"])
        for u in m.call(
            "core_enrol_get_enrolled_users",
            courseid=course_id,
            options=[{"name": "userfields", "value": "id"}],
        )
    }
    roles = {s: ROLE_STUDENT for s in students} | {TEACHER: ROLE_EDITINGTEACHER}
    enrolments = [
        {"roleid": role, "userid": users[name], "courseid": course_id}
        for name, role in roles.items()
        if users[name] not in enrolled
    ]
    if enrolments:
        m.call("enrol_manual_enrol_users", enrolments=enrolments)

    groups = ensure_groups(m, course_id)
    usernames = list(students)
    members = [
        {"groupid": groups[g], "userid": users[u]}
        for i, g in enumerate(GROUPS)
        for u in usernames[i * STUDENTS_PER_GROUP : (i + 1) * STUDENTS_PER_GROUP]
    ]
    m.call(
        "core_group_add_group_members", members=members
    )  # adding a member twice is a no-op

    print(f"course id={course_id}, groups={groups}, users={len(users)}")


if __name__ == "__main__":
    main()
