"""Attacks on the stand's Jobe and its limits, run from a container on the network
`sandbox` (app or worker): JOBE_URL=http://jobe, the key in JOBE_API_KEY_FILE.

The app image has no pytest: it is put to a host directory once, then

    mkdir -m 777 /tmp/jt-deps
    docker compose run --rm --no-deps -v /tmp/jt-deps:/deps worker \
        /usr/local/bin/python -m pip install --target /deps pytest
    docker compose run --rm --no-deps -v ./backend:/src:ro -v /tmp/jt-deps:/deps:ro \
        -e PYTHONPATH=/deps:/src -w /src worker python -m pytest tests/sandbox \
        -m stand -k "jobe or not judge0" -p no:cacheprovider
"""

import os
import socket
import uuid

import httpx
import pytest

from app.judging.compare import outputs_match
from app.sandbox.base import Limits, RunResult
from app.sandbox.jobe import MAX_MEMORY_MB, RUNS_PATH, JobeSandbox
from tests.sandbox.test_judge0 import jobe_from_env

pytestmark = [pytest.mark.stand, pytest.mark.anyio]

LIMITS = Limits(time_ms=5000, memory_mb=MAX_MEMORY_MB)
JOBE_USERS = int(os.environ.get("JOBE_USERS", "4"))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def jobe() -> JobeSandbox:
    return jobe_from_env()


async def run_py(jobe: JobeSandbox, source: str, limits: Limits = LIMITS) -> RunResult:
    [result] = await jobe.run_many("python312", source, [""], limits)
    assert result.status == "ok", result
    return result


def jobe_host() -> str:
    return httpx.URL(os.environ["JOBE_URL"]).host


# --- 1, 4: no network for students, no API without the key --------------------------

PROBE = """
import socket
for host, port in {targets!r}:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(family, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect((host, port))
        print("open", host, port)
    except OSError as exc:
        print("closed", host, port, exc.errno)
    finally:
        s.close()
"""


def targets() -> list[tuple[str, int]]:
    """Jobe's own API (loopback and its address), the app, the host's ssh."""
    jobe_ip = socket.gethostbyname(jobe_host())
    found = [("127.0.0.1", 80), ("::1", 80), (jobe_ip, 80)]
    try:
        found.append((socket.gethostbyname("app"), 8000))
    except OSError:
        pass  # not on the stand's network: no app to aim at
    gateway = os.environ.get("JOBE_GATEWAY") or ".".join(jobe_ip.split(".")[:3] + ["1"])
    found.append((gateway, 22))
    return found


async def test_student_program_reaches_no_one(jobe: JobeSandbox) -> None:
    aims = targets()
    # the same addresses are open to us: the program is stopped, not the address
    with socket.create_connection((aims[2][0], 80), timeout=5):
        pass
    result = await run_py(jobe, PROBE.format(targets=aims))
    lines = result.stdout.splitlines()
    assert len(lines) == len(aims), result
    assert all(line.startswith("closed") for line in lines), result.stdout


async def test_names_do_not_resolve_for_students(jobe: JobeSandbox) -> None:
    # Docker's DNS is at 127.0.0.11: refused like any other socket
    source = (
        "import socket\ntry:\n    print(socket.gethostbyname('app'))\n"
        "except OSError as exc:\n    print('no dns', exc)\n"
    )
    result = await run_py(jobe, source)
    assert result.stdout.startswith("no dns"), result


@pytest.mark.parametrize("headers", [{}, {"X-API-KEY": "0" * 64}])
async def test_runs_need_the_key(headers: dict[str, str]) -> None:
    spec = {"language_id": "python3", "sourcecode": "print(1)", "input": ""}
    async with httpx.AsyncClient(base_url=os.environ["JOBE_URL"], timeout=30) as c:
        response = await c.post(RUNS_PATH, json={"run_spec": spec}, headers=headers)
    assert response.status_code == 403, response.text


# --- 2, 3, 13: nothing passes from run to run, the disk is a bounded tmpfs ----------

SHARED = ["/tmp", "/var/tmp", "/dev/shm", "/run/lock", "/var/crash"]


async def test_files_do_not_pass_to_the_next_run(jobe: JobeSandbox) -> None:
    marker = f"cheat-{uuid.uuid4().hex}"
    paths = [f"{d}/{marker}" for d in [*SHARED, "/var/lib/php/sessions", "/run"]]
    write = (
        f"for p in {paths!r}:\n    try:\n        open(p, 'w').write('answer')\n"
        "        print('wrote', p)\n    except OSError as exc:\n"
        "        print('denied', p, exc.errno)\n"
    )
    first = await run_py(jobe, write)
    written = [line.split()[1] for line in first.stdout.splitlines() if "wrote" in line]
    # the world-writable dirs take files during a run (and the read-only root does not)
    assert written == [f"{d}/{marker}" for d in SHARED], first.stdout
    read = f"import os\nprint([p for p in {paths!r} if os.path.exists(p)])\n"
    for _ in range(JOBE_USERS):  # whichever Jobe user the next run gets
        second = await run_py(jobe, read)
        assert second.stdout.strip() == "[]", second.stdout


async def test_root_is_read_only(jobe: JobeSandbox) -> None:
    source = (
        "import errno\nfor p in ['/home/jobe/x', '/etc/x', '/var/www/x', '/x']:\n"
        "    try:\n        open(p, 'w')\n        print('wrote', p)\n"
        "    except OSError as exc:\n        print('denied', p, exc.errno)\n"
    )
    result = await run_py(jobe, source)
    assert "wrote" not in result.stdout, result.stdout


FILL_TMP = """
import errno
total = 0
for i in range(20):  # 200 MB in files of 10 MB: Jobe caps one file at 20 MB
    try:
        with open(f"/tmp/fill{i}", "wb") as f:
            f.write(b"x" * (10 << 20))
        total += 10
    except OSError as exc:
        print(total, errno.errorcode[exc.errno])
        break
else:
    print(total, "no limit")
"""


async def test_tmp_fills_its_tmpfs_not_the_disk(jobe: JobeSandbox) -> None:
    for _ in range(2):  # the second run gets the space back: the first one's is freed
        result = await run_py(jobe, FILL_TMP)
        total, error = result.stdout.split()
        assert error == "ENOSPC", result.stdout
        assert 32 <= int(total) < 200, result.stdout


# System V IPC objects outlive their process: a run leaves one, the next one reads it
IPC = """
import ctypes, os
libc = ctypes.CDLL(None, use_errno=True)
KEY, CREAT, NAME = {key}, 0o1000, b"/{name}"
if input() == "leave":
    made = [
        libc.shmget(KEY, 4096, CREAT | 0o666),
        libc.semget(KEY, 1, CREAT | 0o666),
        libc.msgget(KEY, CREAT | 0o666),
        libc.mq_open(NAME, os.O_CREAT | os.O_RDWR, 0o666, None),
    ]
    print(*(int(x >= 0) for x in made))
else:
    found = [
        libc.shmget(KEY, 0, 0),
        libc.semget(KEY, 0, 0),
        libc.msgget(KEY, 0),
        libc.mq_open(NAME, os.O_RDONLY),
    ]
    print(*(int(x >= 0) for x in found))
"""


async def test_ipc_objects_do_not_pass_to_the_next_run(jobe: JobeSandbox) -> None:
    source = IPC.format(key=0x1BADF00D, name=f"cheat{uuid.uuid4().hex[:8]}")
    [first] = await jobe.run_many("python312", source, ["leave"], LIMITS)
    # shared memory, a semaphore, a message queue and a POSIX queue: all made
    assert first.status == "ok" and first.stdout.split() == ["1"] * 4, first
    for _ in range(JOBE_USERS):
        [second] = await jobe.run_many("python312", source, ["look"], LIMITS)
        assert second.status == "ok" and second.stdout.split() == ["0"] * 4, second


# Jobe hands out its users under a System V semaphore: a program that takes it and
# exits without SEM_UNDO would stop every run after it
GRAB_JOBE_SEMAPHORE = """
import ctypes
libc = ctypes.CDLL(None, use_errno=True)

class SemBuf(ctypes.Structure):
    _fields_ = [
        ("num", ctypes.c_ushort),
        ("op", ctypes.c_short),
        ("flg", ctypes.c_short),
    ]

ids = [int(line.split()[1]) for line in open("/proc/sysvipc/sem").readlines()[1:]]
for semid in ids:
    op = SemBuf(0, -1, 0o4000)  # IPC_NOWAIT, no SEM_UNDO
    print(semid, libc.semop(semid, ctypes.byref(op), 1), ctypes.get_errno())
"""


async def test_students_cannot_take_jobes_semaphore(jobe: JobeSandbox) -> None:
    result = await run_py(jobe, GRAB_JOBE_SEMAPHORE)
    lines = [line.split() for line in result.stdout.splitlines()]
    assert lines, "Jobe's semaphore is not seen"
    # EACCES: the semaphore is Jobe's (www-data, 0600)
    assert all(rc == "-1" and errno == "13" for _, rc, errno in lines), result.stdout
    await run_py(jobe, "print(1)")  # and Jobe still runs


# --- 5, 6, 8: parallel runs, compilations, Java's threads ---------------------------

BITS = (
    "#include <bits/stdc++.h>\nusing namespace std;\n"
    "int main(){long a,b;cin>>a>>b;vector<long> v{a,b};"
    'println("{}", accumulate(v.begin(), v.end(), 0L));}\n'
)


async def test_heavy_cpp23_compiles_on_every_user_at_once() -> None:
    # <bits/stdc++.h> with -std=gnu++23: once a false ce at 2 s of compile CPU
    jobe = jobe_from_env(parallel=JOBE_USERS)
    stdins = [f"{i} {i}" for i in range(JOBE_USERS)]
    runs = await jobe.run_many("cpp23", BITS, stdins, Limits(1000, MAX_MEMORY_MB))
    assert [r.status for r in runs] == ["ok"] * JOBE_USERS, runs
    assert all(outputs_match(str(2 * i), r.stdout) for i, r in enumerate(runs))
    print("wall ms:", [r.wall_ms for r in runs])


async def test_more_runs_than_users_wait_for_one() -> None:
    jobe = jobe_from_env(parallel=3 * JOBE_USERS)
    busy = "s = 0\nfor i in range(3_000_000):\n    s += i\nprint(s)\n"
    runs = await jobe.run_many("python312", busy, [""] * (3 * JOBE_USERS), LIMITS)
    assert {r.status for r in runs} == {"ok"}, runs


JAVA_THREADS = """
public class Main {
    public static void main(String[] args) throws Exception {
        Thread[] t = new Thread[100];
        for (int i = 0; i < t.length; i++) {
            t[i] = new Thread(() -> {});
            t[i].start();
        }
        for (Thread x : t) x.join();
        System.out.println("ok");
    }
}
"""


async def test_java_with_threads_on_every_user_at_once() -> None:
    # each Java run may take 257 processes: the container's pids_limit fits them all
    jobe = jobe_from_env(parallel=JOBE_USERS)
    runs = await jobe.run_many("java", JAVA_THREADS, [""] * JOBE_USERS, LIMITS)
    assert [r.status for r in runs] == ["ok"] * JOBE_USERS, runs


# --- 7, 12: memory, measured at the task maximum -------------------------------------

ALLOC = {
    "cpp17": "#include <cstdio>\n#include <vector>\n"
    'int main(){long n;scanf("%ld",&n);std::vector<char> v(n<<20,1);'
    'printf("%ld\\n",n+v[0]-1);}\n',
    "go": 'package main\nimport "fmt"\nfunc main(){var n int;fmt.Scan(&n);'
    "b:=make([]byte,n<<20);for i:=range b{b[i]=1};fmt.Println(n)}\n",
    "java": "public class Main{public static void main(String[] a){"
    "int n=new java.util.Scanner(System.in).nextInt();"
    "byte[][] b=new byte[n][];for(int i=0;i<n;i++)b[i]=new byte[1<<20];"
    "System.out.println(n);}}\n",
    "python312": "n = int(input())\nb = bytearray(n << 20)\nprint(n)\n",
}


@pytest.mark.parametrize("lang", list(ALLOC))
async def test_memory_limit_holds(jobe: JobeSandbox, lang: str) -> None:
    # well under the limit runs, over it is mle: Go's extra address space (GoTask,
    # RESERVED_MB) must not let it use much more than the limit
    under = MAX_MEMORY_MB * 6 // 10
    over = MAX_MEMORY_MB * 13 // 10
    ok, mle = await jobe.run_many(lang, ALLOC[lang], [str(under), str(over)], LIMITS)
    assert ok.status == "ok" and outputs_match(str(under), ok.stdout), ok
    assert mle.status == "mle", mle
