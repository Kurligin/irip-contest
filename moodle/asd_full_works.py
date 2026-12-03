"""Works of the ASD-3 demo that show every result of the service (asd_full.py).

Practice «Обходы графа (BFS/DFS)»: task 1 — components, 2 — shortest path in edges,
3 — is there a cycle (directed). Each work: (login, task number, lang, source, what it
should show). Sources are written the way a student would; markers are replaced:
<ZW> zero-width space, <NBSP> no-break space, <TAB> a tab, <LONG> a comment
longer than a line may be (for the formatting check).
"""

ZW, NBSP, TAB = "\u200b", "\u00a0", "\t"
LONG = (
    "# ответ: длина кратчайшего пути из вершины s в вершину t, считая в рёбрах,"
    " или -1, если вершина t недостижима из s"
)


def _src(text: str) -> str:
    return (
        text.replace("<ZW>", ZW)
        .replace("<NBSP>", NBSP)
        .replace("<TAB>", TAB)
        .replace("<LONG>", LONG)
        .lstrip()
    )


# --- task 1: components ------------------------------------------------------

T1_AI_STRONG_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

vector<int> par<ZW>ent;

int find_root(int x) {
    while (par<ZW>ent[x] != x) {
        par<ZW>ent[x] = par<ZW>ent[par<ZW>ent[x]];
        x = par<ZW>ent[x];
    }
    return x;
}

int main() {
    int n, m;
    cin >> n >> m;
    par<ZW>ent.resize(n + 1);
    iota(par<ZW>ent.begin(), par<ZW>ent.end(), 0);
    int components = n;
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        int ra = find_root(a), rb = find_root(b);
        if (ra != rb) {
            par<ZW>ent[ra] = rb;
            components--;
        }
    }
    cout << components << '\n';
}
""")

T1_DSU = _src(r"""
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    root = list(range(n + 1))

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    parts = n
    for i in range(m):
        a, b = find(int(data[2 + 2 * i])), find(int(data[3 + 2 * i]))
        if a != b:
            root[a] = b
            parts -= 1
    print(parts)


main()
""")

T1_TLE_EDGE_SCAN = _src(r"""
from collections import deque

n, m = map(int, input().split())
edges = []
for _ in range(m):
    a, b = map(int, input().split())
    edges.append((a, b))
seen = [False] * (n + 1)
comps = 0
for start in range(1, n + 1):
    if seen[start]:
        continue
    comps += 1
    seen[start] = True
    q = deque([start])
    while q:
        v = q.popleft()
        for a, b in edges:  # соседей ищу перебором всех рёбер
            if a == v and not seen[b]:
                seen[b] = True
                q.append(b)
            elif b == v and not seen[a]:
                seen[a] = True
                q.append(a)
print(comps)
""")

T1_MLE_MATRIX = _src(r"""
n, m = map(int, input().split())
adj = [[False] * (n + 1) for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, input().split())
    adj[a][b] = adj[b][a] = True
used = [False] * (n + 1)
ans = 0
for s in range(1, n + 1):
    if used[s]:
        continue
    ans += 1
    stack = [s]
    used[s] = True
    while stack:
        v = stack.pop()
        for u in range(1, n + 1):
            if adj[v][u] and not used[u]:
                used[u] = True
                stack.append(u)
print(ans)
""")

T1_CE_CPP = _src(r"""
#include <iostream>
#include <vector>
using namespace std;

vector<int> g[20001];
bool was[20001];

void go(int v) {
    was[v] = true;
    for (int u : g[v])
        if (!was[u]) go(u);
}

int main() {
    int n, m;
    cin >> n >> m
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        g[a].push_back(b);
        g[b].push_back(a);
    }
    int k = 0;
    for (int v = 1; v <= n; v++)
        if (!was[v]) {
            go(v);
            k++;
        }
    cout << k << endl;
}
""")

T1_WA_OLE_DEBUG = _src(r"""
import sys
from collections import deque

data = sys.stdin.read().split()
n, m = int(data[0]), int(data[1])
g = [[] for _ in range(n + 1)]
for i in range(m):
    a, b = int(data[2 + 2 * i]), int(data[3 + 2 * i])
    g[a].append(b)
    g[b].append(a)
vis = [0] * (n + 1)
res = 0
for s in range(1, n + 1):
    if vis[s]:
        continue
    res += 1
    vis[s] = 1
    q = deque([s])
    while q:
        v = q.popleft()
        print("из", v, "посещено:", vis)  # отладка
        for u in g[v]:
            if not vis[u]:
                vis[u] = 1
                q.append(u)
print(res)
""")


def only_examples(example_inputs: list[str], example_outputs: list[str]) -> str:
    """Answers of the statement examples written in, 0 for anything else."""
    lines = ["import sys", "", "inp = sys.stdin.read().split()"]
    for i, (given, answer) in enumerate(
        zip(example_inputs, example_outputs, strict=True)
    ):
        word = "if" if i == 0 else "elif"
        lines.append(f"{word} inp == {given.split()!r}:")
        lines.append(f"    print({answer.strip()!r})")
    lines += ["else:", "    print(0)", ""]
    return "\n".join(lines)


# --- task 2: shortest path in edges ------------------------------------------

T2_WA_UNREACHABLE = _src(r"""
from collections import deque

n, m, s, t = map(int, input().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    u, v = map(int, input().split())
    g[u].append(v)
    g[v].append(u)
dist = [0] * (n + 1)
used = [False] * (n + 1)
used[s] = True
q = deque([s])
while q:
    v = q.popleft()
    for u in g[v]:
        if not used[u]:
            used[u] = True
            dist[u] = dist[v] + 1
            q.append(u)
print(dist[t])
""")

T2_FIXED = T2_WA_UNREACHABLE.replace(
    "print(dist[t])", "print(dist[t] if used[t] else -1)"
)

T2_AI_WEAK = _src(r'''
"""Кратчайший путь в невзвешенном графе поиском в ширину."""
from __future__ import annotations

import sys
from collections import deque


def read_graph(data: list[bytes]) -> tuple[int, int, list[list[int]]]:
    """Читает граф из входных данных и возвращает начало, конец и списки смежности."""
    n, m, s, t = (int(x) for x in data[:4])
    graph: list[list[int]] = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v = int(data[4 + 2 * i]), int(data[5 + 2 * i])
        graph[u].append(v)
        graph[v].append(u)
    return s, t, graph


def bfs(graph: list[list[int]], start: int, target: int) -> int:
    """Возвращает длину кратчайшего пути от start до target или -1."""
    # Расстояние<NBSP>-1 означает, что вершина ещё не посещена
    distance: list[int] = [-1] * len(graph)
    distance[start] = 0
    queue: deque[int] = deque([start])
    while queue:
        vertex = queue.popleft()
        for neighbour in graph[vertex]:
            if distance[neighbour] == -1:
                distance[neighbour] = distance[vertex] + 1
                queue.append(neighbour)
    return distance[target]


def main() -> None:
    """Точка входа."""
    s, t, graph = read_graph(sys.stdin.buffer.read().split())
    print(bfs(graph, s, t))


main()
''')

T2_FORMATTING = _src(r"""
from collections import deque


def read():
    n, m, s, t = map(int, input().split())
    g = [[] for _ in range(n + 1)]
    for _ in range(m):
        a, b = map(int, input().split())
        g[a].append(b)
        g[b].append(a)
    return n, s, t, g


def solve(n, s, t, g):
<TAB>d = [-1] * (n + 1)
<TAB>d[s] = 0
<TAB>q = deque([s])
<TAB>while q:
<TAB><TAB>v = q.popleft()
<TAB><TAB>for u in g[v]:
<TAB><TAB><TAB>if d[u] < 0:
<TAB><TAB><TAB><TAB>d[u] = d[v] + 1
<TAB><TAB><TAB><TAB>q.append(u)
<TAB>return d[t]


print(solve(*read()))  <LONG>
""")

# --- task 3: is there a cycle -------------------------------------------------

T3_FORBIDDEN_RECURSION = _src(r"""
import sys

sys.setrecursionlimit(100000)


def has_cycle(v, g, color):
    color[v] = 1
    for u in g[v]:
        if color[u] == 1:
            return True
        if color[u] == 0 and has_cycle(u, g, color):
            return True
    color[v] = 2
    return False


n, m = map(int, sys.stdin.readline().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, sys.stdin.readline().split())
    g[a].append(b)
color = [0] * (n + 1)
found = any(color[v] == 0 and has_cycle(v, g, color) for v in range(1, n + 1))
print("YES" if found else "NO")
""")

T3_ITERATIVE_DFS = _src(r"""
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    g = [[] for _ in range(n + 1)]
    for i in range(m):
        g[int(data[2 + 2 * i])].append(int(data[3 + 2 * i]))
    state = [0] * (n + 1)  # 0 — не были, 1 — в стеке, 2 — вышли
    for root in range(1, n + 1):
        if state[root]:
            continue
        stack = [(root, 0)]
        state[root] = 1
        while stack:
            v, i = stack[-1]
            if i < len(g[v]):
                stack[-1] = (v, i + 1)
                u = g[v][i]
                if state[u] == 1:
                    print("YES")
                    return
                if state[u] == 0:
                    state[u] = 1
                    stack.append((u, 0))
            else:
                state[v] = 2
                stack.pop()
    print("NO")


main()
""")

T3_CLASS_NOT_PASSED = _src(r"""
import sys
from collections import deque


class Graph:
    def __init__(self, n):
        self.n = n
        self.adj = [[] for _ in range(n + 1)]
        self.indeg = [0] * (n + 1)

    def add(self, a, b):
        self.adj[a].append(b)
        self.indeg[b] += 1

    def acyclic(self):
        q = deque(v for v in range(1, self.n + 1) if self.indeg[v] == 0)
        seen = 0
        while q:
            v = q.popleft()
            seen += 1
            for u in self.adj[v]:
                self.indeg[u] -= 1
                if self.indeg[u] == 0:
                    q.append(u)
        return seen == self.n


def main():
    data = sys.stdin.read().split()
    g = Graph(int(data[0]))
    for i in range(int(data[1])):
        g.add(int(data[2 + 2 * i]), int(data[3 + 2 * i]))
    print("NO" if g.acyclic() else "YES")


main()
""")

T3_KAHN_CPP = _src(r"""
#include <bits/stdc++.h>
using namespace std;

int main() {
    int n, m;
    if (scanf("%d %d", &n, &m) != 2) return 0;
    vector<vector<int>> g(n + 1);
    vector<int> in(n + 1, 0);
    for (int i = 0; i < m; i++) {
        int a, b;
        if (scanf("%d %d", &a, &b) != 2) return 0;
        g[a].push_back(b);
        in[b]++;
    }
    queue<int> q;
    for (int v = 1; v <= n; v++)
        if (in[v] == 0) q.push(v);
    int cnt = 0;
    while (!q.empty()) {
        int v = q.front();
        q.pop();
        cnt++;
        for (int u : g[v])
            if (--in[u] == 0) q.push(u);
    }
    puts(cnt < n ? "YES" : "NO");
}
""")

# (login, task number, lang, source, what it shows); before the batch run.
# asd04, task 1: only_examples() of the task's examples, made by the loader.
WORKS = [
    ("asd01", 1, "python", T1_DSU, "пересдала верное после пробных попыток"),
    ("asd03", 1, "cpp", T1_AI_STRONG_CPP, "решено, сильное подозрение на ИИ"),
    ("asd06", 1, "python", T1_TLE_EDGE_SCAN, "TLE на больших, сдано с опозданием"),
    ("asd08", 1, "python", T1_MLE_MATRIX, "MLE на больших, с опозданием"),
    ("asd09", 1, "cpp", T1_CE_CPP, "ошибка компиляции"),
    ("asd10", 1, "python", T1_WA_OLE_DEBUG, "WA и OLE: отладочный вывод"),
    ("asd02", 2, "python", T2_WA_UNREACHABLE, "WA, не проходит пример 2"),
    ("asd07", 2, "python", T2_AI_WEAK, "решено, слабое подозрение на ИИ"),
    ("asd10", 2, "python", T2_FORMATTING, "решено, замечания к оформлению"),
    ("asd05", 3, "python", T3_FORBIDDEN_RECURSION, "решено, запрещённая рекурсия"),
    ("asd11", 3, "python", T3_CLASS_NOT_PASSED, "решено, тема «классы» не пройдена"),
]
# sent while the sandbox is stopped: the examples cannot be checked
WORK_SANDBOX_DOWN = ("asd07", 3, "python", T3_ITERATIVE_DFS, "примеры не проверены")
# sent after the grades are published: waiting for the next run
WORKS_AFTER_PUBLISH = [
    ("asd02", 2, "python", T2_FIXED, "исправил после выставления оценки"),
    ("asd03", 3, "cpp", T3_KAHN_CPP, "новая работа, ждёт проверки"),
]
