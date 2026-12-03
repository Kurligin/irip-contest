"""A group's night check, run inside the worker container.

    python bench_group.py TASK_ID STUDENTS LANG   # LANG: python (the task's reference) | cpp17 | cpp17-std (bits/stdc++.h)

Every student's work runs on every valid test of the task, as the night batch does:
up to 4 submissions at once, Jobe runs shared through the worker's gate (JOBE_USERS - 1).
"""

import asyncio
import sys
import time

from app.config import get_settings
from app.db import SessionLocal
from app.models import Task
from app.sandbox.base import Limits
from app.sandbox.jobe import JobeSandbox

# reads the whole input and sums its numbers: a real compile and a real read of each test
CPP = (
    '#include <cstdio>\nint main(){long long s=0,x;while(scanf("%lld",&x)==1)s+=x;'
    'printf("%lld\\n",s);}\n'
)
# as students write it: the whole standard library, the slowest compile
CPP_STD = "#include <bits/stdc++.h>\n" + CPP


async def main(task_id: int, students: int, lang: str) -> None:
    heavy = lang.endswith("-std")
    lang = lang.removesuffix("-std")
    s = get_settings()
    with SessionLocal() as db:
        task = db.get(Task, task_id)
        assert task is not None
        stdins = [t.input for t in task.tests if t.valid]
        source = (
            task.reference_source if lang == "python" else CPP_STD if heavy else CPP
        )
        limits = Limits(task.time_limit_ms, task.memory_mb)
    with open(s.jobe_api_key_file) as f:  # noqa: ASYNC230 (one read before the runs)
        key = f.read().strip()
    sb = JobeSandbox(s.jobe_url, api_key=key, parallel=s.jobe_users - 1)
    subs = asyncio.Semaphore(s.max_parallel)
    walls: list[float] = []

    async def one() -> list[str]:
        async with subs:
            t0 = time.monotonic()
            runs = await sb.run_many(lang, source, stdins, limits)
            walls.append(time.monotonic() - t0)
            return [r.status for r in runs]

    t0 = time.monotonic()
    results = await asyncio.gather(*(one() for _ in range(students)))
    total = time.monotonic() - t0
    statuses = [x for r in results for x in r]
    bad = len([x for x in statuses if x != "ok"])
    mb = sum(len(i) for i in stdins) / 1e6
    print(
        f"task {task_id} {lang}: {students} students x {len(stdins)} tests"
        f" ({mb:.1f} MB of input) = {len(statuses)} runs in {total:.1f} s,"
        f" {len(statuses) / total:.1f} runs/s, {total / students:.2f} s per work,"
        f" not ok {bad}"
    )


asyncio.run(main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]))
