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

import asyncio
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
        Thread[] t = new Thread[new java.util.Scanner(System.in).nextInt()];
        for (int i = 0; i < t.length; i++) {
            t[i] = new Thread(() -> {  // alive at once: each sleeps
                try { Thread.sleep(500); } catch (InterruptedException e) {}
            });
            t[i].start();
        }
        for (Thread x : t) x.join();
        System.out.println("ok");
    }
}
"""


async def test_java_with_threads_on_every_user_at_once() -> None:
    # a Java run gets 64 processes (JAVA_NUMPROCS): 30 threads of its own fit, 100
    # do not and fail the run, not the container
    jobe = jobe_from_env(parallel=JOBE_USERS)
    runs = await jobe.run_many("java", JAVA_THREADS, ["30"] * JOBE_USERS, LIMITS)
    assert [r.status for r in runs] == ["ok"] * JOBE_USERS, runs
    [many] = await jobe.run_many("java", JAVA_THREADS, ["100"], LIMITS)
    assert many.status in ("re", "mle"), many
    assert "unable to create native thread" in many.stderr, many
    await run_py(jobe, "print(1)")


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


# --- second review: the verdict by the exit code, a run outliving itself, shm -------

EXIT_CODES = {
    # (lang, source, verdict): the answer 3 is right in every one
    "cpp-exit-1": (
        "cpp17",
        '#include <cstdio>\nint main(){puts("3");return 1;}\n',
        "re",
    ),
    "cpp-cerr-no-endl": (
        "cpp17",
        "#include <iostream>\n" 'int main(){std::cerr<<"debug";std::cout<<3<<"\\n";}\n',
        "ok",
    ),
    "cpp-cerr": (
        "cpp17",
        "#include <iostream>\n"
        'int main(){std::cerr<<"debug\\n";std::cout<<3<<"\\n";}\n',
        "ok",
    ),
    "python-exit-2": ("python312", "import sys\nprint(3)\nsys.exit(2)\n", "re"),
    "python-stderr": (
        "python312",
        "import sys\nprint('debug', file=sys.stderr)\nprint(3)\n",
        "ok",
    ),
    "java-exit-1": (
        "java",
        "public class Main{public static void main(String[] a){"
        "System.out.println(3);System.exit(1);}}\n",
        "re",
    ),
    "java-stderr": (
        "java",
        "public class Main{public static void main(String[] a){"
        'System.err.println("debug");System.out.println(3);}}\n',
        "ok",
    ),
    "go-exit-1": (
        "go",
        'package main\nimport ("fmt"; "os")\nfunc main(){fmt.Println(3);os.Exit(1)}\n',
        "re",
    ),
}


@pytest.mark.parametrize("case", list(EXIT_CODES))
async def test_verdict_by_exit_code_not_stderr(jobe: JobeSandbox, case: str) -> None:
    # Jobe alone: exit(1) with nothing on stderr was ok, debug output on stderr was re
    lang, source, verdict = EXIT_CODES[case]
    [result] = await jobe.run_many(lang, source, [""], LIMITS)
    assert result.status == verdict, result
    assert outputs_match("3", result.stdout), result
    assert "@exit=" not in result.stderr, result
    if verdict == "ok":
        assert result.stderr.strip() == "debug", result


# A program that leaves a process behind: a new session (setsid) that forks all the
# time, so Jobe's one pkill sees a pid that is gone and misses its child. It writes a
# marker to /tmp every 100 ms; a run after it must see neither markers nor processes.
ESCAPE = """
import os, time
tag = {tag!r}
if os.fork() == 0:
    os.setsid()
    null = os.open("/dev/null", os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    start = last = time.monotonic()
    while time.monotonic() - start < 60:  # a failed test leaves no process for long
        if os.fork():
            os._exit(0)  # the parent goes, the child goes on with a new pid
        if time.monotonic() - last > 0.1:
            last = time.monotonic()
            try:
                open(f"/tmp/{{tag}}-{{time.time_ns()}}", "w").close()
            except OSError:
                pass
    os._exit(0)
time.sleep(0.5)
print("left", os.getuid())
"""

LOOK = """
import glob, os, time
time.sleep(0.5)
me = {{os.getpid(), os.getppid()}}
uid = str(os.getuid())
mine = []
for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
        status = open(f"/proc/{{pid}}/status").read()
    except OSError:
        continue
    uids = next(line for line in status.splitlines() if line.startswith("Uid:"))
    if uids.split()[1] == uid and int(pid) not in me:
        mine.append(pid)
print(len(glob.glob("/tmp/{tag}-*")), len(mine), uid)
"""


async def test_no_process_outlives_its_run(jobe: JobeSandbox) -> None:
    tag = f"escape-{uuid.uuid4().hex[:8]}"
    first = await run_py(jobe, ESCAPE.format(tag=tag))
    assert first.stdout.startswith("left"), first
    uid = first.stdout.split()[1]
    seen_uids = set()
    for _ in range(JOBE_USERS):  # whichever Jobe user the next run gets
        result = await run_py(jobe, LOOK.format(tag=tag))
        markers, processes, look_uid = result.stdout.split()
        seen_uids.add(look_uid)
        # markers of any user are seen in /tmp, processes only of the same user
        assert (markers, processes) == ("0", "0"), result.stdout
    assert uid in seen_uids, (uid, seen_uids)  # the same user ran after it
    await asyncio.sleep(1)
    result = await run_py(jobe, LOOK.format(tag=tag))
    assert result.stdout.split()[0] == "0", result.stdout


# System V shared memory: detached segments outlive their program until jobe-ipc-clean,
# so all of them together are capped at 64 MB (shmall), one at 64 MB (shmmax): a loop of
# them is not the container's memory. The sysctls are read from /proc, as the program
# sees them.
SHM = """
import ctypes, errno
libc = ctypes.CDLL(None, use_errno=True)
libc.shmat.restype = ctypes.c_void_p
libc.shmat.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
libc.shmdt.argtypes = [ctypes.c_void_p]
IPC_PRIVATE, CREAT, MB = 0, 0o1000, 1 << 20
print(*(open(f"/proc/sys/kernel/{n}").read().strip() for n in ("shmmax", "shmall")))
for i in range(1024):  # 1 GB in 1 MB segments, each filled and detached
    seg = libc.shmget(IPC_PRIVATE, MB, CREAT | 0o600)
    if seg < 0:
        print("stopped", i, errno.errorcode[ctypes.get_errno()])
        break
    addr = libc.shmat(seg, None, 0)
    ctypes.memset(addr, 1, MB)
    libc.shmdt(addr)
else:
    print("stopped never")
print("big", libc.shmget(IPC_PRIVATE, 100 * MB, CREAT | 0o600))
"""

COUNT_IPC = """
# the creator's uid: a column of its own in each file
cuid = {"shm": 9, "msg": 9, "sem": 6}
left = 0
for kind, col in cuid.items():
    rows = [line.split() for line in open(f"/proc/sysvipc/{kind}").readlines()[1:]]
    left += sum(1 for r in rows if 400 <= int(r[col]) <= 499)  # the Jobe users
print(left)
"""


async def test_sysv_shared_memory_is_bounded(jobe: JobeSandbox) -> None:
    result = await run_py(jobe, SHM)
    sysctls, loop, big = result.stdout.splitlines()
    assert sysctls.split() == ["67108864", "16384"], result.stdout
    _, count, error = loop.split()
    assert error == "ENOSPC" and 32 <= int(count) <= 64, result.stdout
    assert big == "big -1", result.stdout  # one segment over shmmax
    # the segments are gone with the run, and Jobe still runs
    after = await run_py(jobe, COUNT_IPC)
    assert after.stdout.strip() == "0", after


# A program hands its IPC objects to another uid (IPC_SET): they are still removed, by
# their creator. ipc_perm starts every *_ds struct: key, then uid at offset 4.
HAND_OVER = """
import ctypes
libc = ctypes.CDLL(None, use_errno=True)
KEY, CREAT, IPC_SET, IPC_STAT = {key}, 0o1000, 1, 2
if input() == "leave":
    ids = [
        ("shm", libc.shmget(KEY, 4096, CREAT | 0o666), libc.shmctl),
        ("msg", libc.msgget(KEY, CREAT | 0o666), libc.msgctl),
        ("sem", libc.semget(KEY, 1, CREAT | 0o666), None),
    ]
    for name, i, ctl in ids:
        buf = ctypes.create_string_buffer(512)
        if ctl is None:  # semctl(id, semnum, cmd, union semun): a pointer
            stat = libc.semctl(i, 0, IPC_STAT, buf)
            ctypes.c_uint32.from_buffer(buf, 4).value = 4242
            print(name, i >= 0, stat, libc.semctl(i, 0, IPC_SET, buf))
        else:
            stat = ctl(i, IPC_STAT, buf)
            ctypes.c_uint32.from_buffer(buf, 4).value = 4242
            print(name, i >= 0, stat, ctl(i, IPC_SET, buf))
else:
    found = [libc.shmget(KEY, 0, 0), libc.msgget(KEY, 0), libc.semget(KEY, 0, 0)]
    print(*(int(x >= 0) for x in found))
"""


async def test_ipc_handed_to_another_uid_is_removed(jobe: JobeSandbox) -> None:
    source = HAND_OVER.format(key=0x2BADF00D)
    [first] = await jobe.run_many("python312", source, ["leave"], LIMITS)
    lines = first.stdout.splitlines()
    # made, IPC_STAT and IPC_SET to uid 4242 went through
    assert first.status == "ok" and lines[:3] == [
        f"{name} True 0 0" for name in ("shm", "msg", "sem")
    ], first
    for _ in range(JOBE_USERS):  # whichever Jobe user the next run gets
        [second] = await jobe.run_many("python312", source, ["look"], LIMITS)
        assert second.status == "ok" and second.stdout.split() == ["0"] * 3, second


# Tens of thousands of IPC objects made the cleaning after a run take a minute: their
# counts are capped (compose.yaml sysctls), and they go in one ipcrm per kind
MANY_IPC = """
import ctypes, errno
libc = ctypes.CDLL(None, use_errno=True)
CREAT = 0o1000
makers = {
    "msg": lambda: libc.msgget(0, CREAT | 0o600),
    "sem": lambda: libc.semget(0, 1, CREAT | 0o600),
    "shm": lambda: libc.shmget(0, 4096, CREAT | 0o600),
}
for name, make in makers.items():
    for i in range(1000):
        if make() < 0:
            print(name, i, errno.errorcode[ctypes.get_errno()])
            break
    else:
        print(name, 1000, "no-limit")
"""


async def test_ipc_counts_are_capped_and_cleaned_fast(jobe: JobeSandbox) -> None:
    result = await run_py(jobe, MANY_IPC)
    for line in result.stdout.splitlines():
        name, count, error = line.split()
        # Jobe's own segment and semaphore set count against the 64
        assert error == "ENOSPC" and 32 <= int(count) <= 64, result.stdout
    assert result.wall_ms < 10_000, result
    after = await run_py(jobe, COUNT_IPC)
    assert after.stdout.strip() == "0", after
    assert after.wall_ms < 5_000, after
