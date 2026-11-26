"""Smoke check of the stand with the read-only `irip-groups` token.

Expects the seeded course: three groups of 25 students. Exits non-zero otherwise.

    python3 moodle/check.py
"""

from __future__ import annotations

import os
import sys

from seed import COURSE_SHORTNAME, GROUPS, STUDENTS_PER_GROUP, Moodle, load_env


def main() -> int:
    load_env()
    admin = Moodle(os.environ["MOODLE_URL"], os.environ["MOODLE_ADMIN_WS_TOKEN"])
    reader = Moodle(os.environ["MOODLE_URL"], os.environ["MOODLE_WS_TOKEN"])
    found = admin.call(
        "core_course_get_courses_by_field", field="shortname", value=COURSE_SHORTNAME
    )
    course_id = int(found["courses"][0]["id"])
    groups = reader.call("core_group_get_course_groups", courseid=course_id)
    members = reader.call(
        "core_group_get_group_members", groupids=[g["id"] for g in groups]
    )
    sizes = {
        g["name"]: len(m["userids"])
        for g in groups
        for m in members
        if m["groupid"] == g["id"]
    }
    print(f"course id={course_id}, group sizes={sizes}")
    return 0 if sizes == {g: STUDENTS_PER_GROUP for g in GROUPS} else 1


if __name__ == "__main__":
    sys.exit(main())
