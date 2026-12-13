"""Works that give the ASD-3 demo students a past (asd_past.py).

EXAM: everybody's four works in «Контрольная работа №1», a month before «Обходы графа»,
in the hand the same student writes with there. Most are right; in every group one test
stops two or three students of the four. TRAVERSALS: new works in «Обходы графа»: one
not in the student's own hand, and a solution that two students sent.

Run it here to see which tests every work passes (python3 and g++ needed):

    python3 moodle/asd_past_works.py
"""

from __future__ import annotations

from asd_full_works import _src

EXAM_TITLES = (
    "Двудольный граф",
    "Порядок прохождения курсов",
    "Самый большой остров",
    "Ход конём",
)

# --- asd01: everything read at once, one-letter names, no comments ------------

A01_BIPARTITE = _src(r"""
import sys

data = sys.stdin.read().split()
n, m = int(data[0]), int(data[1])
p = list(range(2 * n + 2))


def root(x):
    while p[x] != x:
        p[x] = p[p[x]]
        x = p[x]
    return x


ok = True
for i in range(m):
    a, b = int(data[2 + 2 * i]), int(data[3 + 2 * i])
    if root(a) == root(b):
        ok = False
        break
    p[root(a)] = root(b + n + 1)
    p[root(b)] = root(a + n + 1)
print("YES" if ok else "NO")
""")

A01_COURSES = _src(r"""
import sys
from heapq import heappop, heappush


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    g = [[] for _ in range(n + 1)]
    d = [0] * (n + 1)
    for i in range(m):
        a, b = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        g[a].append(b)
        d[b] += 1
    h = []
    for v in range(1, n + 1):
        if d[v] == 0:
            heappush(h, v)
    res = []
    while h:
        v = heappop(h)
        res.append(v)
        for u in g[v]:
            d[u] -= 1
            if d[u] == 0:
                heappush(h, u)
    if len(res) < n:
        print(-1)
    else:
        print(*res)


main()
""")

A01_ISLAND = _src(r"""
import sys


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    s = "".join(data[2:])
    root = list(range(n * m))
    size = [1] * (n * m)

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    def join(x, y):
        a, b = find(x), find(y)
        if a != b:
            root[a] = b
            size[b] += size[a]

    for i in range(n * m):
        if s[i] == "#":
            if i % m and s[i - 1] == "#":
                join(i, i - 1)
            if i >= m and s[i - m] == "#":
                join(i, i - m)
    print(max([size[i] for i in range(n * m) if s[i] == "#"] + [0]))


main()
""")

A01_KNIGHT = _src(r"""
import sys
from collections import deque

data = sys.stdin.read().split()
n, a, b, s, t = map(int, data)
w = n + 4
d = [-2] * (w * w)
for i in range(n):
    for j in range(n):
        d[(i + 2) * w + j + 2] = -1
x = (a + 1) * w + b + 1
d[x] = 0
q = deque([x])
while q:
    v = q.popleft()
    for k in (2 * w + 1, 2 * w - 1, w + 2, w - 2):
        for u in (v + k, v - k):
            if d[u] == -1:
                d[u] = d[v] + 1
                q.append(u)
print(d[(s + 1) * w + t + 1])
""")

# --- asd02: input() line by line, dist / used, no functions -------------------

A02_BIPARTITE = _src(r"""
from collections import deque

n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    u, v = map(int, input().split())
    g[u].append(v)
    g[v].append(u)
dist = [0] * (n + 1)
used = [False] * (n + 1)
used[1] = True
q = deque([1])
while q:
    v = q.popleft()
    for u in g[v]:
        if not used[u]:
            used[u] = True
            dist[u] = dist[v] + 1
            q.append(u)
ans = "YES"
for v in range(1, n + 1):
    for u in g[v]:
        if used[v] and dist[u] % 2 == dist[v] % 2:
            ans = "NO"
print(ans)
""")

A02_COURSES = _src(r"""
import heapq

n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
cnt = [0] * (n + 1)
for _ in range(m):
    u, v = map(int, input().split())
    g[u].append(v)
    cnt[v] += 1
q = [v for v in range(1, n + 1) if cnt[v] == 0]
used = [False] * (n + 1)
ans = []
while q:
    v = heapq.heappop(q)
    used[v] = True
    ans.append(v)
    for u in g[v]:
        cnt[u] -= 1
        if cnt[u] == 0 and not used[u]:
            heapq.heappush(q, u)
print(*ans if len(ans) == n else [-1])
""")

A02_ISLAND = _src(r"""
from collections import deque

n, m = map(int, input().split())
g = [input() for _ in range(n)]
used = [[False] * m for _ in range(n)]
best = 0
for i in range(n):
    for j in range(m):
        if g[i][j] == "." or used[i][j]:
            continue
        used[i][j] = True
        q = deque([(i, j)])
        cnt = 0
        while q:
            x, y = q.popleft()
            cnt += 1
            for dx, dy in (0, 1), (1, 0), (0, -1), (-1, 0):
                u, v = x + dx, y + dy
                if u < 0 or v < 0 or u >= n or v >= m:
                    continue
                if g[u][v] == "#" and not used[u][v]:
                    used[u][v] = True
                    q.append((u, v))
        best = max(best, cnt)
print(best)
""")

A02_KNIGHT = _src(r"""
from collections import deque

n = int(input())
a, b, c, d = map(int, input().split())
dist = {(a, b): 0}
q = deque([(a, b)])
while q:
    x, y = q.popleft()
    if x == c and y == d:
        break
    for dx in (-2, -1, 1, 2):
        for dy in (-2, -1, 1, 2):
            if abs(dx) == abs(dy):
                continue
            u, v = x + dx, y + dy
            if 1 <= u <= n and 1 <= v <= n and (u, v) not in dist:
                dist[u, v] = dist[x, y] + 1
                q.append((u, v))
print(dist.get((c, d), -1))
""")

# --- asd03: C++, bits/stdc++.h, words joined with an underscore ---------------

A03_BIPARTITE_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

vector<vector<int>> graph_list;
vector<int> color;
bool is_ok = true;

void paint(int v, int c) {
    color[v] = c;
    for (int to : graph_list[v]) {
        if (color[to] == 0) {
            paint(to, 3 - c);
        } else if (color[to] == c) {
            is_ok = false;
        }
    }
}

int main() {
    int n, m;
    cin >> n >> m;
    graph_list.resize(n + 1);
    color.resize(n + 1);
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        graph_list[a].push_back(b);
        graph_list[b].push_back(a);
    }
    paint(1, 1);
    cout << (is_ok ? "YES" : "NO") << '\n';
}
""")

A03_COURSES_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

int main() {
    int n, m;
    cin >> n >> m;
    vector<vector<int>> next_list(n + 1);
    vector<int> in_count(n + 1, 0);
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        next_list[a].push_back(b);
        in_count[b]++;
    }
    set<int> ready;
    for (int v = 1; v <= n; v++)
        if (in_count[v] == 0) ready.insert(v);
    vector<int> order;
    while (!ready.empty()) {
        int v = *ready.begin();
        ready.erase(ready.begin());
        order.push_back(v);
        for (int to : next_list[v])
            if (--in_count[to] == 0) ready.insert(to);
    }
    if ((int)order.size() < n) {
        cout << -1 << '\n';
        return 0;
    }
    for (int v : order) cout << v << ' ';
    cout << '\n';
}
""")

A03_ISLAND_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

int main() {
    int n, m;
    cin >> n >> m;
    vector<string> sea(n + 2, string(m + 2, '.'));
    for (int i = 1; i <= n; i++) {
        string row;
        cin >> row;
        for (int j = 1; j <= m; j++) sea[i][j] = row[j - 1];
    }
    int max_size = 0;
    for (int i = 1; i <= n; i++) {
        for (int j = 1; j <= m; j++) {
            if (sea[i][j] == '.') continue;
            int cur_size = 0;
            queue<pair<int, int>> q;
            q.push({i, j});
            sea[i][j] = '.';
            while (!q.empty()) {
                int x = q.front().first, y = q.front().second;
                q.pop();
                cur_size++;
                if (sea[x + 1][y] == '#') sea[x + 1][y] = '.', q.push({x + 1, y});
                if (sea[x - 1][y] == '#') sea[x - 1][y] = '.', q.push({x - 1, y});
                if (sea[x][y + 1] == '#') sea[x][y + 1] = '.', q.push({x, y + 1});
                if (sea[x][y - 1] == '#') sea[x][y - 1] = '.', q.push({x, y - 1});
            }
            max_size = max(max_size, cur_size);
        }
    }
    cout << max_size << '\n';
}
""")

A03_KNIGHT_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

int step_x[8] = {1, 1, -1, -1, 2, 2, -2, -2};
int step_y[8] = {2, -2, 2, -2, 1, -1, 1, -1};

int main() {
    int n, x1, y1, x2, y2;
    cin >> n >> x1 >> y1 >> x2 >> y2;
    vector<vector<int>> dist(n + 1, vector<int>(n + 1, -1));
    queue<pair<int, int>> q;
    q.push({x1, y1});
    dist[x1][y1] = 0;
    while (!q.empty()) {
        auto [x, y] = q.front();
        q.pop();
        for (int k = 0; k < 8; k++) {
            int new_x = x + step_x[k], new_y = y + step_y[k];
            if (new_x < 1 || new_y < 1 || new_x > n || new_y > n) continue;
            if (dist[new_x][new_y] != -1) continue;
            dist[new_x][new_y] = dist[x][y] + 1;
            q.push({new_x, new_y});
        }
    }
    cout << dist[x2][y2] << '\n';
}
""")

# --- asd04: `inp`, single quotes, no functions --------------------------------

A04_BIPARTITE = _src(r"""
import sys

inp = sys.stdin.read().split()
n = int(inp[0])
near = [[] for i in range(n + 1)]
for i in range(2, len(inp), 2):
    a = int(inp[i])
    b = int(inp[i + 1])
    near[a].append(b)
    near[b].append(a)
color = [0] * (n + 1)
color[1] = 1
todo = [1]
good = True
while todo:
    v = todo.pop()
    for u in near[v]:
        if color[u] == 0:
            color[u] = -color[v]
            todo.append(u)
        elif color[u] == color[v]:
            good = False
if good:
    print('YES')
else:
    print('NO')
""")

A04_COURSES = _src(r"""
import sys
import heapq

inp = sys.stdin.read().split()
n = int(inp[0])
need = [0] * (n + 1)
then = {}
for i in range(2, len(inp), 2):
    a = int(inp[i])
    b = int(inp[i + 1])
    then.setdefault(a, []).append(b)
    need[b] += 1
free = []
for i in range(1, n + 1):
    if need[i] == 0:
        free.append(i)
order = []
while free:
    v = heapq.heappop(free)
    order.append(str(v))
    for u in then.get(v, []):
        need[u] -= 1
        if need[u] == 0:
            heapq.heappush(free, u)
if len(order) == n:
    print(' '.join(order))
else:
    print('-1')
""")

A04_ISLAND = _src(r"""
import sys

inp = sys.stdin.read().split()
land = set()
for i, row in enumerate(inp[2:]):
    for j, cell in enumerate(row):
        if cell == '#':
            land.add((i, j))
best = 0
while land:
    todo = [land.pop()]
    size = 0
    while todo:
        i, j = todo.pop()
        size += 1
        for cell in [(i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)]:
            if cell in land:
                land.remove(cell)
                todo.append(cell)
    if size > best:
        best = size
print(best)
""")

A04_KNIGHT = _src(r"""
import sys

inp = sys.stdin.read().split()
n = int(inp[0])
start = (int(inp[1]), int(inp[2]))
end = (int(inp[3]), int(inp[4]))
moves = [(1, 2), (2, 1), (1, -2), (2, -1), (-1, 2), (-2, 1), (-1, -2), (-2, -1)]
seen = {start}
wave = [start]
step = 0
while wave and end not in seen:
    step += 1
    new = []
    for x, y in wave:
        for a, b in moves:
            cell = (x + a, y + b)
            if 0 < cell[0] <= n and 0 < cell[1] <= n and cell not in seen:
                seen.add(cell)
                new.append(cell)
    wave = new
if end in seen:
    print(step)
else:
    print('-1')
""")

# --- asd05: recursion wherever it fits, input() -------------------------------

A05_BIPARTITE = _src(r"""
import sys

sys.setrecursionlimit(100000)


def paint_part(v, c, g, color):
    color[v] = c
    for u in g[v]:
        if color[u] == c:
            return False
        if color[u] == 0 and not paint_part(u, 3 - c, g, color):
            return False
    return True


n, m = map(int, sys.stdin.readline().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, sys.stdin.readline().split())
    g[a].append(b)
    g[b].append(a)
color = [0] * (n + 1)
good = all(color[v] != 0 or paint_part(v, 1, g, color) for v in range(1, n + 1))
print("YES" if good else "NO")
""")

A05_COURSES = _src(r"""
import sys
from bisect import insort

n, m = map(int, sys.stdin.readline().split())
g = [[] for _ in range(n + 1)]
cnt = [0] * (n + 1)
for _ in range(m):
    a, b = map(int, sys.stdin.readline().split())
    g[a].append(b)
    cnt[b] += 1
free = [v for v in range(1, n + 1) if cnt[v] == 0]


def take_course(v):
    for u in g[v]:
        cnt[u] -= 1
        if cnt[u] == 0:
            insort(free, u)


order = []
while free:
    v = free.pop(0)
    order.append(v)
    take_course(v)
if len(order) < n:
    order = [-1]
print(*order)
""")

A05_ISLAND = _src(r"""
n, m = map(int, input().split())
g = [list(input()) for _ in range(n)]


def dfs(x, y):
    if x < 0 or y < 0 or x == n or y == m or g[x][y] != "#":
        return 0
    g[x][y] = "."
    return 1 + dfs(x + 1, y) + dfs(x - 1, y) + dfs(x, y + 1) + dfs(x, y - 1)


ans = 0
for x in range(n):
    for y in range(m):
        ans = max(ans, dfs(x, y))
print(ans)
""")

A05_KNIGHT = _src(r"""
n = int(input())
a, b, c, d = map(int, input().split())
used = [[False] * (n + 1) for _ in range(n + 1)]
cnt = [[0] * (n + 1) for _ in range(n + 1)]


def next_cells(x, y):
    res = []
    for p, q in (1, 2), (2, 1):
        for u in (x - p, x + p):
            for v in (y - q, y + q):
                if 1 <= u <= n and 1 <= v <= n and not used[u][v]:
                    used[u][v] = True
                    cnt[u][v] = cnt[x][y] + 1
                    res.append((u, v))
    return res


used[a][b] = True
now = [(a, b)]
while now:
    now = [z for x, y in now for z in next_cells(x, y)]
print(cnt[c][d])
""")

# --- asd06: straightforward loops, a short comment now and then ---------------

A06_BIPARTITE = _src(r"""
n, m = map(int, input().split())
edges = []
for _ in range(m):
    a, b = map(int, input().split())
    edges.append((a, b))
color = [0] * (n + 1)
for start, _ in edges:
    if color[start]:
        continue
    color[start] = 1
    changed = True
    while changed:  # крашу, пока ещё есть что красить
        changed = False
        for a, b in edges:
            if color[a] and not color[b]:
                color[b] = 3 - color[a]
                changed = True
            elif color[b] and not color[a]:
                color[a] = 3 - color[b]
                changed = True
ok = True
for a, b in edges:
    if color[a] == color[b]:
        ok = False
print("YES" if ok else "NO")
""")

A06_COURSES = _src(r"""
n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
need = [0] * (n + 1)
for _ in range(m):
    a, b = map(int, input().split())
    g[a].append(b)
    need[b] += 1
done = [False] * (n + 1)
order = []
for _ in range(n):
    v = -1
    for i in range(1, n + 1):
        if not done[i] and need[i] == 0:
            v = i
            break
    if v == -1:
        break
    done[v] = True
    order.append(v)
    for u in g[v]:
        need[u] -= 1
if len(order) == n:
    print(*order)
else:
    print(-1)
""")

A06_ISLAND = _src(r"""
from collections import deque

n, m = map(int, input().split())
sea = ""
for _ in range(n):
    sea += input() + "."  # справа ещё столбец воды
w = m + 1
seen = [c == "." for c in sea] + [True] * w
best = 0
for start in range(n * w):
    if seen[start]:
        continue
    seen[start] = True
    q = deque([start])
    size = 0
    while q:
        v = q.popleft()
        size += 1
        for u in (v - 1, v + 1, v - w, v + w):
            if not seen[u]:
                seen[u] = True
                q.append(u)
    if size > best:
        best = size
print(best)
""")

A06_KNIGHT = _src(r"""
from collections import deque

n = int(input())
a, b, c, d = map(int, input().split())
jumps = [(1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)]
seen = {(a, b)}
q = deque([(a, b, 0)])
v = q.popleft()
while v[:2] != (c, d):
    for i, j in jumps:
        x, y = v[0] + i, v[1] + j
        if x < 1 or y < 1 or x > n or y > n:
            continue
        if (x, y) not in seen:
            seen.add((x, y))
            q.append((x, y, v[2] + 1))
    v = q.popleft()
print(v[2])
""")

# --- asd07: main(), the whole input at once, states explained in Russian ------

A07_BIPARTITE = _src(r"""
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    g = [[] for _ in range(n + 1)]
    for i in range(m):
        a, b = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        g[a].append(b)
        g[b].append(a)
    side = [0] * (n + 1)  # 0 — не были, 1 и -1 — доли
    for root in range(1, n + 1):
        if side[root]:
            continue
        side[root] = 1
        stack = [root]
        while stack:
            v = stack.pop()
            for u in g[v]:
                if side[u] == side[v]:
                    print("NO")
                    return
                if side[u] == 0:
                    side[u] = -side[v]
                    stack.append(u)
    print("YES")


main()
""")

A07_COURSES = _src(r"""
import sys
from heapq import heapify, heappop, heappush


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    g = [[] for _ in range(n + 1)]
    left = [0] * (n + 1)  # сколько курсов ещё не пройдено до этого
    for i in range(m):
        v, u = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        g[v].append(u)
        left[u] += 1
    heap = [v for v in range(1, n + 1) if not left[v]]
    heapify(heap)
    order = []
    while heap:
        v = heappop(heap)
        order.append(str(v))
        for u in g[v]:
            left[u] -= 1
            if left[u] == 0:
                heappush(heap, u)
    print(" ".join(order) if len(order) == n else -1)


main()
""")

A07_ISLAND = _src(r"""
import sys


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    g = [list(row) for row in data[2:]]
    best = 0
    for i in range(n):
        for j in range(m):
            if g[i][j] == ".":
                continue
            g[i][j] = "."
            stack = [(i, j)]  # клетки острова, соседей которых не смотрели
            size = 0
            while stack:
                x, y = stack.pop()
                size += 1
                if x > 0 and g[x - 1][y] == "#":
                    g[x - 1][y] = "."
                    stack.append((x - 1, y))
                if y > 0 and g[x][y - 1] == "#":
                    g[x][y - 1] = "."
                    stack.append((x, y - 1))
                if x + 1 < n and g[x + 1][y] == "#":
                    g[x + 1][y] = "."
                    stack.append((x + 1, y))
                if y + 1 < m and g[x][y + 1] == "#":
                    g[x][y + 1] = "."
                    stack.append((x, y + 1))
            best = max(best, size)
    print(best)


main()
""")

A07_KNIGHT = _src(r"""
import sys


def main():
    data = sys.stdin.read().split()
    n, a, b, c, d = (int(x) for x in data)
    state = [[-1] * (n + 1) for _ in range(n + 1)]  # -1 — не были
    state[a][b] = 0
    queue = [(a, b)]
    for x, y in queue:
        if x == c and y == d:
            break
        for i in (-2, -1, 1, 2):
            for j in (3 - abs(i), abs(i) - 3):
                u, v = x + i, y + j
                if 0 < u <= n and 0 < v <= n and state[u][v] < 0:
                    state[u][v] = state[x][y] + 1
                    queue.append((u, v))
    print(state[c][d])


main()
""")

# --- asd08: input(), adj / used / ans, no comments ----------------------------

A08_BIPARTITE = _src(r"""
n, m = map(int, input().split())
adj = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, input().split())
    adj[a].append(b)
    adj[b].append(a)
used = [0] * (n + 1)
ans = "YES"
for s in range(1, n + 1):
    if used[s]:
        continue
    used[s] = 1
    layer = [s]
    k = 1
    while layer:
        new = []
        for v in layer:
            for u in adj[v]:
                if used[u] == k:
                    ans = "NO"
                if not used[u]:
                    used[u] = 3 - k
                    new.append(u)
        layer = new
        k = 3 - k
print(ans)
""")

A08_COURSES = _src(r"""
import heapq

n, m = map(int, input().split())
adj = [[] for _ in range(n + 1)]
before = [set() for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, input().split())
    adj[a].append(b)
    before[b].add(a)
h = [s for s in range(1, n + 1) if not before[s]]
ans = []
while h:
    v = heapq.heappop(h)
    ans.append(v)
    for u in set(adj[v]):
        before[u].remove(v)
        if not before[u]:
            heapq.heappush(h, u)
if len(ans) != n:
    ans = [-1]
print(*ans)
""")

A08_ISLAND = _src(r"""
n, m = map(int, input().split())
g = [[False] * (m + 2)]
for _ in range(n):
    g.append([False] + [c == "#" for c in input()] + [False])
g.append([False] * (m + 2))
ans = 0
for a in range(1, n + 1):
    for b in range(1, m + 1):
        if not g[a][b]:
            continue
        stack = [(a, b)]
        k = 0
        while stack:
            v, u = stack.pop()
            if not g[v][u]:
                continue
            g[v][u] = False
            k += 1
            stack += [(v - 1, u), (v + 1, u), (v, u - 1), (v, u + 1)]
        ans = max(ans, k)
print(ans)
""")

A08_KNIGHT = _src(r"""
from collections import deque

n = int(input())
a, b, s, t = map(int, input().split())
hod = [(1, 2), (1, -2), (-1, 2), (-1, -2), (2, 1), (2, -1), (-2, 1), (-2, -1)]
INF = 10**9
d = [[INF] * (n + 1) for _ in range(n + 1)]
d[a][b] = 0
q = deque([(a, b)])
while q:
    v, u = q.popleft()
    for i, j in hod:
        if v + i in range(1, n + 1) and u + j in range(1, n + 1):
            if d[v + i][u + j] > d[v][u] + 1:
                d[v + i][u + j] = d[v][u] + 1
                q.append((v + i, u + j))
print(d[s][t])
""")

# --- asd09: C++, global arrays, go(), endl ------------------------------------

A09_BIPARTITE_CPP = _src(r"""
#include <iostream>
#include <vector>
using namespace std;

vector<int> g[20001];
int col[20001];

bool go(int v, int c) {
    col[v] = c;
    for (int u : g[v]) {
        if (col[u] == c) return false;
        if (!col[u] && !go(u, -c)) return false;
    }
    return true;
}

int main() {
    int n, m;
    cin >> n >> m;
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        g[a].push_back(b);
        g[b].push_back(a);
    }
    bool ok = true;
    for (int v = 1; v <= n; v++)
        if (!col[v] && !go(v, 1)) ok = false;
    if (ok)
        cout << "YES" << endl;
    else
        cout << "NO" << endl;
}
""")

A09_COURSES_CPP = _src(r"""
#include <iostream>
#include <queue>
#include <vector>
using namespace std;

vector<int> g[20001];
int deg[20001];

int main() {
    int n, m;
    cin >> n >> m;
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        g[a].push_back(b);
        deg[b]++;
    }
    queue<int> q;
    for (int v = 1; v <= n; v++)
        if (!deg[v]) q.push(v);
    vector<int> res;
    while (!q.empty()) {
        int v = q.front();
        q.pop();
        res.push_back(v);
        for (int u : g[v])
            if (--deg[u] == 0) q.push(u);
    }
    if (res.size() != n) {
        cout << -1 << endl;
    } else {
        for (int v : res) cout << v << " ";
        cout << endl;
    }
}
""")

A09_ISLAND_CPP = _src(r"""
#include <iostream>
#include <vector>
using namespace std;

int n, m;
char a[302][302];

int go(int i, int j) {
    vector<int> st;
    st.push_back(i * 302 + j);
    int k = 0;
    while (!st.empty()) {
        int x = st.back() / 302, y = st.back() % 302;
        st.pop_back();
        if (a[x][y] != '#') continue;
        a[x][y] = '.';
        k++;
        for (int d : {1, -1}) {
            st.push_back((x + d) * 302 + y);
            st.push_back(x * 302 + y + d);
        }
    }
    return k;
}

int main() {
    cin >> n >> m;
    for (int i = 1; i <= n; i++)
        for (int j = 1; j <= m; j++) cin >> a[i][j];
    int best = 0;
    for (int i = 1; i <= n; i++)
        for (int j = 1; j <= m; j++) best = max(best, go(i, j));
    cout << best << endl;
}
""")

A09_KNIGHT_CPP = _src(r"""
#include <iostream>
#include <vector>
using namespace std;

int d[251][251];

int main() {
    int n, a, b, x, y;
    cin >> n >> a >> b >> x >> y;
    vector<pair<int, int>> q;
    q.push_back({a, b});
    d[a][b] = 1;
    for (int k = 0; k < q.size(); k++) {
        int i = q[k].first, j = q[k].second;
        for (int u = max(1, i - 2); u <= min(n, i + 2); u++)
            for (int v = max(1, j - 2); v <= min(n, j + 2); v++) {
                int s = (u - i) * (u - i) + (v - j) * (v - j);
                if (s == 5 && !d[u][v]) {
                    d[u][v] = d[i][j] + 1;
                    q.push_back({u, v});
                }
            }
    }
    cout << d[x][y] - 1 << endl;
}
""")

# --- asd10: read() and solve(), tabs inside solve -----------------------------

A10_BIPARTITE = _src(r"""
from collections import deque


def read():
    n, m = map(int, input().split())
    g = [[] for _ in range(n + 1)]
    for _ in range(m):
        a, b = map(int, input().split())
        g[a].append(b)
        g[b].append(a)
    return n, g


def solve(n, g):
<TAB>vis = [0] * (n + 1)
<TAB>for s in range(1, n + 1):
<TAB><TAB>if vis[s]:
<TAB><TAB><TAB>continue
<TAB><TAB>vis[s] = 1
<TAB><TAB>q = deque([s])
<TAB><TAB>while q:
<TAB><TAB><TAB>v = q.popleft()
<TAB><TAB><TAB>for u in g[v]:
<TAB><TAB><TAB><TAB>if vis[u] == vis[v]:
<TAB><TAB><TAB><TAB><TAB>return "NO"
<TAB><TAB><TAB><TAB>if not vis[u]:
<TAB><TAB><TAB><TAB><TAB>vis[u] = 3 - vis[v]
<TAB><TAB><TAB><TAB><TAB>q.append(u)
<TAB>return "YES"


print(solve(*read()))  # YES, если ни у какого ребра концы не одного цвета, иначе NO
""")

A10_COURSES = _src(r"""
import sys
from collections import deque

data = sys.stdin.read().split()
n, m = int(data[0]), int(data[1])
g = [[] for _ in range(n + 1)]
k = [0] * (n + 1)
for i in range(m):
    a, b = int(data[2 + 2 * i]), int(data[3 + 2 * i])
    g[a].append(b)
    k[b] += 1
q = deque()
for s in range(1, n + 1):
    if k[s] == 0:
        q.append(s)
res = []
while q:
    v = q.popleft()
    res.append(v)
    for u in sorted(g[v]):  # по порядку
        k[u] -= 1
        if k[u] == 0:
            q.append(u)
if len(res) < n:
    res = [-1]
print(*res)
""")

A10_ISLAND = _src(r"""
from collections import deque


def read():
    n, m = map(int, input().split())
    return n, m, [input() for _ in range(n)]


def solve(n, m, g):
<TAB>vis = [[0] * m for _ in range(n)]
<TAB>res = 0
<TAB>for s in range(n * m):
<TAB><TAB>a, b = divmod(s, m)
<TAB><TAB>if vis[a][b] or g[a][b] == ".":
<TAB><TAB><TAB>continue
<TAB><TAB>vis[a][b] = 1
<TAB><TAB>q = deque([s])
<TAB><TAB>k = 0
<TAB><TAB>while q:
<TAB><TAB><TAB>a, b = divmod(q.popleft(), m)
<TAB><TAB><TAB>k += 1
<TAB><TAB><TAB>for u, v in (a, b + 1), (a, b - 1), (a + 1, b), (a - 1, b):
<TAB><TAB><TAB><TAB>if 0 <= u < n and 0 <= v < m and g[u][v] == "#" and not vis[u][v]:
<TAB><TAB><TAB><TAB><TAB>vis[u][v] = 1
<TAB><TAB><TAB><TAB><TAB>q.append(u * m + v)
<TAB><TAB>res = max(res, k)
<TAB>return res


print(solve(*read()))  # ответ: сколько клеток в самом большом острове, 0 — суши нет
""")

A10_KNIGHT = _src(r"""
import sys
from collections import deque

data = sys.stdin.read().split()
n = int(data[0])
a, b, s, t = int(data[1]), int(data[2]), int(data[3]), int(data[4])
d = {(s, t): 0}  # от конца
q = deque([(s, t)])
while q and (a, b) not in d:
    u, v = q.popleft()
    for x in range(max(1, u - 2), min(n, u + 2) + 1):
        if x == u:
            continue
        k = 3 - abs(x - u)
        for y in (v - k, v + k):
            if 1 <= y <= n and (x, y) not in d:
                d[x, y] = d[u, v] + 1
                q.append((x, y))
print(d.get((a, b), -1))
""")

# --- asd11: a class for the data and main() -----------------------------------

A11_BIPARTITE = _src(r"""
import sys


class Graph:
    def __init__(self, n):
        self.n = n
        self.adj = [[] for _ in range(n + 1)]
        self.color = [None] * (n + 1)

    def add(self, a, b):
        self.adj[a].append(b)
        self.adj[b].append(a)

    def paint(self, s):
        self.color[s] = True
        stack = [s]
        while stack:
            v = stack.pop()
            for u in self.adj[v]:
                if self.color[u] is None:
                    self.color[u] = not self.color[v]
                    stack.append(u)

    def two_parts(self):
        for v in range(1, self.n + 1):
            if self.color[v] is None:
                self.paint(v)
        for v in range(1, self.n + 1):
            if any(self.color[u] == self.color[v] for u in self.adj[v]):
                return False
        return True


def main():
    data = sys.stdin.read().split()
    g = Graph(int(data[0]))
    for i in range(int(data[1])):
        g.add(int(data[2 + 2 * i]), int(data[3 + 2 * i]))
    print("YES" if g.two_parts() else "NO")


main()
""")

A11_COURSES = _src(r"""
import sys
from collections import deque


class Plan:
    def __init__(self, n):
        self.n = n
        self.adj = [[] for _ in range(n + 1)]
        self.indeg = [0] * (n + 1)

    def add(self, a, b):
        self.adj[a].append(b)
        self.indeg[b] += 1

    def order(self):
        q = deque(v for v in range(1, self.n + 1) if self.indeg[v] == 0)
        res = []
        while q:
            v = q.popleft()
            res.append(v)
            for u in self.adj[v]:
                self.indeg[u] -= 1
                if self.indeg[u] == 0:
                    q.append(u)
        return res if len(res) == self.n else [-1]


def main():
    data = sys.stdin.read().split()
    p = Plan(int(data[0]))
    for i in range(int(data[1])):
        p.add(int(data[2 + 2 * i]), int(data[3 + 2 * i]))
    print(*p.order())


main()
""")

A11_ISLAND = _src(r"""
import sys


class Sea:
    def __init__(self, rows):
        self.rows = rows
        self.seen = set()

    def land(self, x, y):
        if x < 0 or y < 0 or x >= len(self.rows) or y >= len(self.rows[0]):
            return False
        return self.rows[x][y] == "#" and (x, y) not in self.seen

    def size(self, x, y):
        self.seen.add((x, y))
        stack = [(x, y)]
        res = 0
        while stack:
            a, b = stack.pop()
            res += 1
            for u, v in [(a + 1, b), (a, b + 1), (a - 1, b), (a, b - 1)]:
                if self.land(u, v):
                    self.seen.add((u, v))
                    stack.append((u, v))
        return res


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    s = Sea(data[2:])
    print(max(s.size(x, y) for x in range(n) for y in range(m) if s.land(x, y)))


main()
""")

A11_KNIGHT = _src(r"""
import sys
from collections import deque


class Board:
    def __init__(self, n):
        self.n = n
        self.steps = [[-1] * n for _ in range(n)]

    def near(self, x, y):
        for a, b in [(1, 2), (2, 1), (2, -1), (1, -2)]:
            for k in (1, -1):
                u, v = x + a * k, y + b * k
                if 0 <= u < self.n and 0 <= v < self.n:
                    yield u, v

    def walk(self, x, y):
        self.steps[x][y] = 0
        q = deque([(x, y)])
        while q:
            x, y = q.popleft()
            for u, v in self.near(x, y):
                if self.steps[u][v] < 0:
                    self.steps[u][v] = self.steps[x][y] + 1
                    q.append((u, v))


def main():
    data = [int(x) for x in sys.stdin.read().split()]
    b = Board(data[0])
    b.walk(data[1] - 1, data[2] - 1)
    print(b.steps[data[3] - 1][data[4] - 1])


main()
""")

# --- asd12: no spaces around the signs, Russian words in Latin letters, i=i+1 ---

A12_BIPARTITE = _src(r"""
n,m=map(int,input().split())
sosed=[[] for i in range(n+1)]
for i in range(m):
    a,b=map(int,input().split())
    sosed[a].append(b)
    sosed[b].append(a)
cvet=[0]*(n+1)
otvet='YES'
for nach in range(1,n+1):
    if cvet[nach]!=0:
        continue
    cvet[nach]=1
    och=[nach]
    k=0
    while k<len(och):
        a=och[k]
        k=k+1
        for b in sosed[a]:
            if cvet[b]==0:
                cvet[b]=3-cvet[a]
                och.append(b)
            elif cvet[b]==cvet[a]:
                otvet='NO'
print(otvet)
""")

A12_COURSES = _src(r"""
import heapq
n,m=map(int,input().split())
sosed=[[] for i in range(n+1)]
kol=[0]*(n+1)
for i in range(m):
    a,b=map(int,input().split())
    sosed[a].append(b)
    kol[b]=kol[b]+1
och=[]
for i in range(1,n+1):
    if kol[i]==0:
        heapq.heappush(och,i)
otvet=[]
while len(och)>0:
    a=heapq.heappop(och)
    otvet.append(a)
    for b in sosed[a]:
        kol[b]=kol[b]-1
        if kol[b]==0:
            heapq.heappush(och,b)
if len(otvet)==n:
    print(*otvet)
else:
    print(-1)
""")

A12_ISLAND = _src(r"""
n,m=map(int,input().split())
karta=[]
for i in range(n):
    karta.append(list(input()))
otvet=0
for i in range(n):
    for j in range(m):
        if karta[i][j]=='#':
            karta[i][j]='.'
            och=[[i,j]]
            kol=0
            while kol<len(och):
                a,b=och[kol]
                kol=kol+1
                if a+1<n and karta[a+1][b]=='#':
                    karta[a+1][b]='.'
                    och.append([a+1,b])
                if a>0 and karta[a-1][b]=='#':
                    karta[a-1][b]='.'
                    och.append([a-1,b])
                if b+1<m and karta[a][b+1]=='#':
                    karta[a][b+1]='.'
                    och.append([a,b+1])
                if b>0 and karta[a][b-1]=='#':
                    karta[a][b-1]='.'
                    och.append([a,b-1])
            if kol>otvet:
                otvet=kol
print(otvet)
""")

A12_KNIGHT = _src(r"""
n=int(input())
a,b,c,d=map(int,input().split())
hod=[[1,2],[2,1],[-1,2],[-2,1],[1,-2],[2,-1],[-1,-2],[-2,-1]]
pole=[[-1]*(n+1) for i in range(n+1)]
pole[a][b]=0
och=[[a,b]]
k=0
while k<len(och) and pole[c][d]==-1:
    x,y=och[k]
    k=k+1
    for i in range(8):
        u=x+hod[i][0]
        v=y+hod[i][1]
        if u>0 and v>0 and u<=n and v<=n and pole[u][v]==-1:
            pole[u][v]=pole[x][y]+1
            och.append([u,v])
print(pole[c][d])
""")

# (login, lang, the four works, what stops them)
EXAM: list[tuple[str, str, tuple[str, str, str, str], str]] = [
    ("asd01", "python", (A01_BIPARTITE, A01_COURSES, A01_ISLAND, A01_KNIGHT), ""),
    (
        "asd02",
        "python",
        (A02_BIPARTITE, A02_COURSES, A02_ISLAND, A02_KNIGHT),
        "1: красит только часть графа с вершиной 1",
    ),
    (
        "asd03",
        "cpp",
        (A03_BIPARTITE_CPP, A03_COURSES_CPP, A03_ISLAND_CPP, A03_KNIGHT_CPP),
        "1: красит только часть графа с вершиной 1",
    ),
    (
        "asd04",
        "python",
        (A04_BIPARTITE, A04_COURSES, A04_ISLAND, A04_KNIGHT),
        "1: красит только часть графа с вершиной 1",
    ),
    (
        "asd05",
        "python",
        (A05_BIPARTITE, A05_COURSES, A05_ISLAND, A05_KNIGHT),
        "3: глубина рекурсии; 4: 0 вместо -1",
    ),
    (
        "asd06",
        "python",
        (A06_BIPARTITE, A06_COURSES, A06_ISLAND, A06_KNIGHT),
        "2: перебор всех курсов на каждом шаге; 4: очередь кончилась",
    ),
    ("asd07", "python", (A07_BIPARTITE, A07_COURSES, A07_ISLAND, A07_KNIGHT), ""),
    (
        "asd08",
        "python",
        (A08_BIPARTITE, A08_COURSES, A08_ISLAND, A08_KNIGHT),
        "4: бесконечность вместо -1",
    ),
    (
        "asd09",
        "cpp",
        (A09_BIPARTITE_CPP, A09_COURSES_CPP, A09_ISLAND_CPP, A09_KNIGHT_CPP),
        "2: обычная очередь вместо наименьшего номера",
    ),
    (
        "asd10",
        "python",
        (A10_BIPARTITE, A10_COURSES, A10_ISLAND, A10_KNIGHT),
        "2: обычная очередь вместо наименьшего номера",
    ),
    (
        "asd11",
        "python",
        (A11_BIPARTITE, A11_COURSES, A11_ISLAND, A11_KNIGHT),
        "2: обычная очередь вместо наименьшего номера; 3: нет островов",
    ),
    ("asd12", "python", (A12_BIPARTITE, A12_COURSES, A12_ISLAND, A12_KNIGHT), ""),
]

# --- new works in «Обходы графа» ----------------------------------------------

# not the hand of A12_*: long names, annotations, docstrings
T1_NOT_HIS_HAND = _src(r'''
import sys
from collections import deque


def build_adjacency(
    vertex_count: int, edge_list: list[tuple[int, int]]
) -> list[list[int]]:
    """Строит списки смежности неориентированного графа."""
    adjacency_lists: list[list[int]] = [[] for _ in range(vertex_count + 1)]
    for first_vertex, second_vertex in edge_list:
        adjacency_lists[first_vertex].append(second_vertex)
        adjacency_lists[second_vertex].append(first_vertex)
    return adjacency_lists


def visit_component(
    adjacency_lists: list[list[int]], start_vertex: int, visited_flags: list[bool]
) -> None:
    """Отмечает все вершины, достижимые из начальной."""
    visited_flags[start_vertex] = True
    vertex_queue: deque[int] = deque([start_vertex])
    while vertex_queue:
        current_vertex = vertex_queue.popleft()
        for next_vertex in adjacency_lists[current_vertex]:
            if not visited_flags[next_vertex]:
                visited_flags[next_vertex] = True
                vertex_queue.append(next_vertex)


def count_components(adjacency_lists: list[list[int]]) -> int:
    """Возвращает число компонент связности."""
    visited_flags = [False] * len(adjacency_lists)
    component_count = 0
    for vertex in range(1, len(adjacency_lists)):
        if not visited_flags[vertex]:
            visit_component(adjacency_lists, vertex, visited_flags)
            component_count += 1
    return component_count


def main() -> None:
    """Читает граф и печатает ответ."""
    input_numbers = [int(token) for token in sys.stdin.read().split()]
    vertex_count = input_numbers[0]
    edge_list = list(zip(input_numbers[2::2], input_numbers[3::2]))
    print(count_components(build_adjacency(vertex_count, edge_list)))


if __name__ == "__main__":
    main()
''')

T2_FIRST_CPP = _src(r"""
#include <iostream>
#include <queue>
#include <vector>
using namespace std;

vector<int> g[20001];
int d[20001];

int main() {
    int n, m, s, t;
    cin >> n >> m >> s >> t;
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        g[a].push_back(b);
        g[b].push_back(a);
    }
    for (int v = 1; v <= n; v++) d[v] = -1;
    d[s] = 0;
    queue<int> q;
    q.push(s);
    while (!q.empty()) {
        int v = q.front();
        q.pop();
        for (int u : g[v])
            if (d[u] == -1) {
                d[u] = d[v] + 1;
                q.push(u);
            }
    }
    cout << d[t] << endl;
}
""")

T2_COPY_CPP = _src(r"""
#include <iostream>
#include <queue>
#include <vector>
using namespace std;

vector<int> graph[20001];
int len[20001];

int main() {
    int n, m, from, to;
    cin >> n >> m >> from >> to;
    for (int j = 0; j < m; j++) {
        int x, y;
        cin >> x >> y;
        graph[x].push_back(y);
        graph[y].push_back(x);
    }
    for (int k = 1; k <= n; k++) len[k] = -1;
    len[from] = 0;
    queue<int> order;
    order.push(from);
    while (!order.empty()) {
        int cur = order.front();
        order.pop();
        for (int next : graph[cur])
            if (len[next] == -1) {
                len[next] = len[cur] + 1;
                order.push(next);
            }
    }
    cout << len[to] << endl;
}
""")

T2_FIRST_MORE_CPP = (
    T2_FIRST_CPP.replace(
        "    int n, m, s, t;\n",
        "    ios::sync_with_stdio(false);\n    cin.tie(0);\n    int n, m, s, t;\n",
    )
    .replace(
        "    for (int v = 1;",
        "    if (s == t) {\n        cout << 0 << endl;\n        return 0;\n    }\n"
        "    for (int v = 1;",
    )
    .replace(
        "        q.pop();\n",
        "        q.pop();\n        if (v == t) break;  // дальше не нужно\n",
    )
)

# (login, task number, lang, source, what it shows, hours after the first of them);
# no one of these had the task handed in
TRAVERSALS: list[tuple[str, int, str, str, str, int]] = [
    ("asd09", 2, "cpp", T2_FIRST_CPP, "решено, сдал первым", 0),
    ("asd12", 1, "python", T1_NOT_HIS_HAND, "решено, почерк отличается", 2),
    ("asd05", 2, "cpp", T2_COPY_CPP, "то же решение с другими именами", 4),
    ("asd09", 2, "cpp", T2_FIRST_MORE_CPP, "дополнил своё, остался первым", 7),
]


# --- local self-check ---------------------------------------------------------


def _check() -> None:
    """Every work on every test of its task: the answers of the C++ reference."""
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    from asd_tasks import tasks

    tmp = Path(tempfile.mkdtemp())
    # clang has no such header: these are enough for the works
    (tmp / "bits").mkdir()
    heads = "algorithm iostream map numeric queue set stack string vector".split()
    (tmp / "bits/stdc++.h").write_text("".join(f"#include <{h}>\n" for h in heads))
    gcc = ["g++", "-O2", "-std=c++17", "-idirafter", str(tmp)]

    def command(name: str, lang: str, source: str) -> list[str]:
        src = tmp / f"{name}.{'py' if lang == 'python' else 'cpp'}"
        src.write_text(source, encoding="utf-8")
        if lang == "python":
            return [sys.executable, str(src)]
        exe = src.with_suffix("")
        subprocess.run([*gcc, "-o", exe, src], check=True)
        return [str(exe)]

    def run(cmd: list[str], stdin: str) -> str:
        try:
            res = subprocess.run(
                cmd, input=stdin, capture_output=True, text=True, timeout=2, check=False
            )
        except subprocess.TimeoutExpired:
            return "<TLE>"
        return res.stdout if res.returncode == 0 else "<RE>"

    refs = {}
    for key in ("kr1", "bfs"):
        for number, task in enumerate(tasks(key), 1):
            cases = [(f"пример {i}", e[0]) for i, e in enumerate(task["examples"], 1)]
            cases += [(label, inp) for _, label, inp in task["tests"]]
            ref = command(f"{key}{number}", "cpp", task["cpp"])
            refs[key, number] = [(label, inp, run(ref, inp)) for label, inp in cases]
    assert tuple(t["title"] for t in tasks("kr1")) == EXAM_TITLES
    works = [
        (login, "kr1", number, lang, source)
        for login, lang, sources, _ in EXAM
        for number, source in enumerate(sources, 1)
    ] + [(w[0], "bfs", *w[1:4]) for w in TRAVERSALS]
    for i, (login, key, number, lang, source) in enumerate(works):
        cmd = command(f"work{i}", lang, source)
        failed = []
        for label, inp, answer in refs[key, number]:
            got = run(cmd, inp)
            if got.split() != answer.split():
                failed.append(label + (f" {got}" if got[:1] == "<" else ""))
        total = len(refs[key, number])
        print(f"{login} {key} {number}: {total - len(failed)}/{total} {failed or ''}")


if __name__ == "__main__":
    _check()
