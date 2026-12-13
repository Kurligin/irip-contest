"""Tasks of the ASD-3 demo course (graphs): statements, references, test inputs, works.

Data only, read by `asd_app.py` inside the app container; expected outputs there come
from running the Python reference in the sandbox. Run it here to cross-check both
references and the examples locally (python3 and g++ needed):

    python3 moodle/asd_tasks.py

"""

from __future__ import annotations

import random
from typing import Any

Test = tuple[str, str, str]  # kind, label, input

N_MAX = 20000
M_MAX = 50000


# --- input builders ---------------------------------------------------------


def _graph(n: int, edges: list[tuple[int, ...]], head: str = "") -> str:
    first = f"{n} {len(edges)}" + (f" {head}" if head else "")
    return "\n".join([first, *(" ".join(map(str, e)) for e in edges)]) + "\n"


def _pairs(rng: random.Random, n: int, m: int) -> list[tuple[int, int]]:
    """m random edges u != v (n >= 2)."""
    out = []
    while len(out) < m:
        u, v = rng.randint(1, n), rng.randint(1, n)
        if u != v:
            out.append((u, v))
    return out


def _weighted(
    rng: random.Random, edges: list[tuple[int, int]], lo: int, hi: int
) -> list[tuple[int, int, int]]:
    return [(u, v, rng.randint(lo, hi)) for u, v in edges]


def _tree(rng: random.Random, n: int) -> list[tuple[int, int]]:
    """A random tree on a shuffled 1..n."""
    order = list(range(1, n + 1))
    rng.shuffle(order)
    return [(order[rng.randrange(i)], order[i]) for i in range(1, n)]


def _chain(n: int) -> list[tuple[int, int]]:
    return [(i, i + 1) for i in range(1, n)]


def _dag(rng: random.Random, n: int, m: int) -> list[tuple[int, int]]:
    """Edges go forward in a hidden random order, so there is no cycle."""
    rank = list(range(1, n + 1))
    rng.shuffle(rank)
    edges = []
    for u, v in _pairs(rng, n, m):
        a, b = sorted((u, v), key=lambda x: rank[x - 1])
        edges.append((a, b))
    return edges


def _bipartite(rng: random.Random, n: int, m: int) -> list[tuple[int, int]]:
    side = [rng.randint(0, 1) for _ in range(n + 1)]
    side[1], side[2] = 0, 1  # both sides non-empty
    edges = []
    while len(edges) < m:
        u, v = rng.randint(1, n), rng.randint(1, n)
        if side[u] != side[v]:
            edges.append((u, v))
    return edges


# --- statements -------------------------------------------------------------

GRAPH_INPUT = (
    "В первой строке — числа $n$ и $m$: количество вершин и рёбер "
    "($1 \\le n \\le 2 \\cdot 10^4$, $0 \\le m \\le 5 \\cdot 10^4$). "
)

PRACTICES: dict[str, list[dict[str, Any]]] = {}


def _tests_components(rng: random.Random) -> list[Test]:
    return [
        ("edge", "Одна вершина", "1 0\n"),
        ("edge", "Петли и кратные рёбра", _graph(5, [(1, 1), (2, 3), (3, 2), (2, 3)])),
        (
            "easy",
            "Лес из трёх деревьев",
            _graph(9, [(1, 2), (2, 3), (4, 5), (6, 7), (7, 8), (8, 9)]),
        ),
        ("medium", "Случайный граф, n = 1000", _graph(1000, _pairs(rng, 1000, 700))),
        ("killer", "Цепочка из 20 000 вершин", _graph(N_MAX, _chain(N_MAX))),
        (
            "killer",
            "Случайный граф, n = 20 000",
            _graph(N_MAX, _pairs(rng, N_MAX, 15000)),
        ),
    ]


def _tests_distance(rng: random.Random) -> list[Test]:
    big = _chain(N_MAX) + _pairs(rng, N_MAX, 30)
    return [
        ("edge", "s = t", _graph(1, [], "1 1")),
        ("edge", "Вершина недостижима", _graph(4, [(1, 2), (3, 4)], "1 4")),
        (
            "easy",
            "Цикл из шести вершин",
            _graph(6, [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 1)], "1 5"),
        ),
        (
            "medium",
            "Случайный граф, n = 1000",
            _graph(1000, _pairs(rng, 1000, 1500), "1 1000"),
        ),
        (
            "medium",
            "Случайный граф, n = 2000",
            _graph(2000, _pairs(rng, 2000, 2500), "17 1999"),
        ),
        ("killer", "Цепочка с хордами, n = 20 000", _graph(N_MAX, big, f"1 {N_MAX}")),
    ]


def _tests_cycle(rng: random.Random) -> list[Test]:
    dag = _dag(rng, 1000, 3000)
    u, v = dag[0]
    return [
        ("edge", "Петля", _graph(2, [(1, 2), (2, 2)])),
        ("edge", "Без рёбер", "3 0\n"),
        ("easy", "Цикл из трёх вершин", _graph(4, [(1, 2), (2, 3), (3, 1), (3, 4)])),
        ("medium", "Ациклический граф, n = 1000", _graph(1000, dag)),
        (
            "medium",
            "Ациклический граф и одно обратное ребро",
            _graph(1000, dag + [(v, u)]),
        ),
        ("killer", "Цепочка из 20 000 вершин", _graph(N_MAX, _chain(N_MAX))),
    ]


PRACTICES["bfs"] = [
    {
        "title": "Компоненты связности",
        "statement": """\
Дан неориентированный граф. Найдите число его компонент связности — максимальных
множеств вершин, в которых от любой вершины можно дойти до любой другой.

В графе могут быть петли и кратные рёбра. Изолированная вершина — отдельная компонента.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — два числа $u$ и $v$
($1 \\le u, v \\le n$): ребро между вершинами $u$ и $v$.

### Формат вывода

Одно число — количество компонент связности.
""",
        "examples": [
            ("6 4\n1 2\n2 3\n4 5\n1 3\n", "3\n"),
            ("3 0\n", "3\n"),
        ],
        "tests": _tests_components,
        "python": """\
import sys
from collections import deque


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        adj[u].append(v)
        adj[v].append(u)
    seen = [False] * (n + 1)
    count = 0
    for s in range(1, n + 1):
        if seen[s]:
            continue
        count += 1
        seen[s] = True
        queue = deque([s])
        while queue:
            u = queue.popleft()
            for v in adj[u]:
                if not seen[v]:
                    seen[v] = True
                    queue.append(v)
    print(count)


main()
""",
        "cpp": """\
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<int>> adj(n + 1);
    for (int i = 0; i < m; ++i) {
        int u, v;
        std::cin >> u >> v;
        adj[u].push_back(v);
        adj[v].push_back(u);
    }
    std::vector<bool> seen(n + 1, false);
    int count = 0;
    for (int s = 1; s <= n; ++s) {
        if (seen[s]) {
            continue;
        }
        ++count;
        seen[s] = true;
        std::queue<int> q;
        q.push(s);
        while (!q.empty()) {
            int u = q.front();
            q.pop();
            for (int v : adj[u]) {
                if (!seen[v]) {
                    seen[v] = true;
                    q.push(v);
                }
            }
        }
    }
    std::cout << count << "\\n";
    return 0;
}
""",
    },
    {
        "title": "Кратчайший путь по числу рёбер",
        "statement": """\
Дан неориентированный граф без весов и две вершины $s$ и $t$. Найдите наименьшее
число рёбер в пути из $s$ в $t$. Если пути нет, выведите $-1$.

Подсказка: поиск в ширину обходит вершины в порядке неубывания расстояния от $s$.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В той же строке — номера вершин $s$ и $t$ ($1 \\le s, t \\le n$).
В каждой из следующих $m$ строк — ребро $u$ $v$.

### Формат вывода

Одно число — длина кратчайшего пути в рёбрах или $-1$.
""",
        "examples": [
            ("5 5 1 5\n1 2\n2 3\n3 5\n1 4\n4 5\n", "2\n"),
            ("3 1 1 3\n1 2\n", "-1\n"),
        ],
        "tests": _tests_distance,
        "python": """\
import sys
from collections import deque


def main():
    data = sys.stdin.buffer.read().split()
    n, m, s, t = int(data[0]), int(data[1]), int(data[2]), int(data[3])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v = int(data[4 + 2 * i]), int(data[5 + 2 * i])
        adj[u].append(v)
        adj[v].append(u)
    dist = [-1] * (n + 1)
    dist[s] = 0
    queue = deque([s])
    while queue:
        u = queue.popleft()
        for v in adj[u]:
            if dist[v] == -1:
                dist[v] = dist[u] + 1
                queue.append(v)
    print(dist[t])


main()
""",
        "cpp": """\
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m, s, t;
    std::cin >> n >> m >> s >> t;
    std::vector<std::vector<int>> adj(n + 1);
    for (int i = 0; i < m; ++i) {
        int u, v;
        std::cin >> u >> v;
        adj[u].push_back(v);
        adj[v].push_back(u);
    }
    std::vector<int> dist(n + 1, -1);
    dist[s] = 0;
    std::queue<int> q;
    q.push(s);
    while (!q.empty()) {
        int u = q.front();
        q.pop();
        for (int v : adj[u]) {
            if (dist[v] == -1) {
                dist[v] = dist[u] + 1;
                q.push(v);
            }
        }
    }
    std::cout << dist[t] << "\\n";
    return 0;
}
""",
    },
    {
        "title": "Есть ли цикл",
        "starred": True,
        "statement": """\
Дан ориентированный граф. Определите, есть ли в нём цикл — путь из хотя бы одной дуги,
который начинается и заканчивается в одной вершине. Петля $u \\to u$ тоже цикл.

Рекурсивный обход в глубину на цепочке из $2 \\cdot 10^4$ вершин может не уложиться
в глубину стека: обход стоит написать без рекурсии.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — дуга $u \\to v$ ($1 \\le u, v \\le n$).

### Формат вывода

`YES`, если цикл есть, иначе `NO`.
""",
        "examples": [
            ("3 3\n1 2\n2 3\n3 1\n", "YES\n"),
            ("4 3\n1 2\n1 3\n3 4\n", "NO\n"),
        ],
        "tests": _tests_cycle,
        "python": """\
import sys
from collections import deque


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    indeg = [0] * (n + 1)
    for i in range(m):
        u, v = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        adj[u].append(v)
        indeg[v] += 1
    # Kahn: a vertex on a cycle never reaches in-degree 0
    queue = deque(v for v in range(1, n + 1) if indeg[v] == 0)
    done = 0
    while queue:
        u = queue.popleft()
        done += 1
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    print("YES" if done < n else "NO")


main()
""",
        "cpp": """\
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<int>> adj(n + 1);
    std::vector<int> indeg(n + 1, 0);
    for (int i = 0; i < m; ++i) {
        int u, v;
        std::cin >> u >> v;
        adj[u].push_back(v);
        ++indeg[v];
    }
    std::queue<int> q;
    for (int v = 1; v <= n; ++v) {
        if (indeg[v] == 0) {
            q.push(v);
        }
    }
    int done = 0;
    while (!q.empty()) {
        int u = q.front();
        q.pop();
        ++done;
        for (int v : adj[u]) {
            if (--indeg[v] == 0) {
                q.push(v);
            }
        }
    }
    std::cout << (done < n ? "YES" : "NO") << "\\n";
    return 0;
}
""",
    },
]


def _tests_dijkstra(rng: random.Random) -> list[Test]:
    big = _tree(rng, N_MAX) + _pairs(rng, N_MAX, M_MAX - N_MAX + 1)
    return [
        ("edge", "Одна вершина", "1 0\n"),
        ("edge", "Недостижимые вершины", _graph(4, [(1, 2, 5), (3, 4, 1)])),
        (
            "easy",
            "Рёбра нулевого веса",
            _graph(4, [(1, 2, 0), (2, 3, 0), (1, 3, 1), (3, 4, 0)]),
        ),
        (
            "medium",
            "Длинное ребро короче обходного пути",
            _graph(3, [(1, 2, 10**9), (2, 3, 10**9), (1, 3, 10**9)]),
        ),
        (
            "medium",
            "Случайный граф, n = 1000",
            _graph(1000, _weighted(rng, _pairs(rng, 1000, 3000), 1, 1000)),
        ),
        (
            "killer",
            "Случайный граф, n = 20 000",
            _graph(N_MAX, _weighted(rng, big, 1, 10**9)),
        ),
    ]


def _tests_paths_count(rng: random.Random) -> list[Test]:
    # 40 diamonds in a row: 2^40 shortest paths
    diamonds = []
    for k in range(40):
        a, b, c, d = 3 * k + 1, 3 * k + 2, 3 * k + 3, 3 * k + 4
        diamonds += [(a, b, 1), (a, c, 1), (b, d, 1), (c, d, 1)]
    big = _tree(rng, N_MAX) + _pairs(rng, N_MAX, M_MAX - N_MAX + 1)
    big_directed = [(u, v) if rng.random() < 0.5 else (v, u) for u, v in big]
    return [
        ("edge", "Одна вершина", "1 0\n"),
        ("edge", "Вершина n недостижима", _graph(3, [(1, 2, 1), (3, 2, 1)])),
        (
            "easy",
            "Кратные дуги одного веса",
            _graph(2, [(1, 2, 5), (1, 2, 5), (1, 2, 7)]),
        ),
        ("medium", "Сорок ромбов: 2^40 путей", _graph(121, diamonds)),
        (
            "medium",
            "Малые веса, много равных путей",
            _graph(
                1000,
                _weighted(
                    rng, [tuple(sorted(e)) for e in _pairs(rng, 1000, 5000)], 1, 3
                ),
            ),
        ),
        (
            "killer",
            "Случайный граф, n = 20 000",
            _graph(N_MAX, _weighted(rng, big_directed, 1, 5)),
        ),
    ]


PRACTICES["dijkstra"] = [
    {
        "title": "Расстояния от столицы",
        "statement": """\
В стране $n$ городов, столица — город $1$. Города соединены $m$ двусторонними дорогами,
у каждой дороги длина $w$. Для каждого города найдите длину кратчайшего пути из столицы.

Длины неотрицательны, поэтому подходит алгоритм Дейкстры с кучей: $O((n + m) \\log n)$.
Ответ может не поместиться в 32-битный тип.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — дорога $u$ $v$ $w$
($1 \\le u, v \\le n$, $0 \\le w \\le 10^9$).

### Формат вывода

$n$ чисел через пробел: расстояние от города $1$ до городов $1, 2, \\ldots, n$.
Для недостижимого города выведите $-1$.
""",
        "examples": [
            ("4 4\n1 2 5\n1 3 1\n3 2 2\n2 4 1\n", "0 3 1 4\n"),
            ("3 1\n1 2 7\n", "0 7 -1\n"),
        ],
        "tests": _tests_dijkstra,
        "python": """\
import heapq
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v, w = int(data[2 + 3 * i]), int(data[3 + 3 * i]), int(data[4 + 3 * i])
        adj[u].append((v, w))
        adj[v].append((u, w))
    inf = float("inf")
    dist = [inf] * (n + 1)
    dist[1] = 0
    heap = [(0, 1)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        for v, w in adj[u]:
            if d + w < dist[v]:
                dist[v] = d + w
                heapq.heappush(heap, (dist[v], v))
    print(" ".join(str(d) if d != inf else "-1" for d in dist[1:]))


main()
""",
        "cpp": """\
#include <functional>
#include <iostream>
#include <queue>
#include <utility>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<std::pair<int, long long>>> adj(n + 1);
    for (int i = 0; i < m; ++i) {
        int u, v;
        long long w;
        std::cin >> u >> v >> w;
        adj[u].push_back({v, w});
        adj[v].push_back({u, w});
    }
    const long long INF = -1;
    std::vector<long long> dist(n + 1, INF);
    using Item = std::pair<long long, int>;
    std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
    dist[1] = 0;
    heap.push({0, 1});
    while (!heap.empty()) {
        auto [d, u] = heap.top();
        heap.pop();
        if (d > dist[u]) {
            continue;
        }
        for (auto [v, w] : adj[u]) {
            if (dist[v] == INF || d + w < dist[v]) {
                dist[v] = d + w;
                heap.push({dist[v], v});
            }
        }
    }
    for (int v = 1; v <= n; ++v) {
        std::cout << dist[v] << (v < n ? " " : "\\n");
    }
    return 0;
}
""",
    },
    {
        "title": "Число кратчайших путей",
        "starred": True,
        "statement": """\
Дан ориентированный граф, веса дуг положительны. Найдите длину $d$ кратчайшего пути
из вершины $1$ в вершину $n$ и количество $c$ различных путей этой длины. Пути различны,
если отличаются хотя бы одной дугой (кратные дуги считаются разными).

Количество бывает огромным, выведите его по модулю $10^9 + 7$.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — дуга $u \\to v$ веса $w$
($1 \\le u, v \\le n$, $1 \\le w \\le 10^9$).

### Формат вывода

Два числа $d$ и $c \\bmod (10^9 + 7)$. Если вершина $n$ недостижима, выведите $-1$.
""",
        "examples": [
            ("4 4\n1 2 1\n1 3 1\n2 4 1\n3 4 1\n", "2 2\n"),
            ("3 2\n1 2 4\n1 3 10\n", "10 1\n"),
        ],
        "tests": _tests_paths_count,
        "python": """\
import heapq
import sys

MOD = 10**9 + 7


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v, w = int(data[2 + 3 * i]), int(data[3 + 3 * i]), int(data[4 + 3 * i])
        adj[u].append((v, w))
    inf = float("inf")
    dist = [inf] * (n + 1)
    ways = [0] * (n + 1)
    dist[1], ways[1] = 0, 1
    heap = [(0, 1)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        # weights are positive: ways[u] is final once u leaves the heap
        for v, w in adj[u]:
            if d + w < dist[v]:
                dist[v], ways[v] = d + w, ways[u]
                heapq.heappush(heap, (dist[v], v))
            elif d + w == dist[v]:
                ways[v] = (ways[v] + ways[u]) % MOD
    print(-1 if dist[n] == inf else "%d %d" % (dist[n], ways[n]))


main()
""",
        "cpp": """\
#include <functional>
#include <iostream>
#include <queue>
#include <utility>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    const long long MOD = 1000000007LL;
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<std::pair<int, long long>>> adj(n + 1);
    for (int i = 0; i < m; ++i) {
        int u, v;
        long long w;
        std::cin >> u >> v >> w;
        adj[u].push_back({v, w});
    }
    std::vector<long long> dist(n + 1, -1), ways(n + 1, 0);
    using Item = std::pair<long long, int>;
    std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
    dist[1] = 0;
    ways[1] = 1;
    heap.push({0, 1});
    while (!heap.empty()) {
        auto [d, u] = heap.top();
        heap.pop();
        if (d > dist[u]) {
            continue;
        }
        for (auto [v, w] : adj[u]) {
            if (dist[v] == -1 || d + w < dist[v]) {
                dist[v] = d + w;
                ways[v] = ways[u];
                heap.push({dist[v], v});
            } else if (d + w == dist[v]) {
                ways[v] = (ways[v] + ways[u]) % MOD;
            }
        }
    }
    if (dist[n] == -1) {
        std::cout << -1 << "\\n";
    } else {
        std::cout << dist[n] << " " << ways[n] << "\\n";
    }
    return 0;
}
""",
    },
]


def _connected(
    rng: random.Random, n: int, m: int, hi: int
) -> list[tuple[int, int, int]]:
    edges = _tree(rng, n) + (_pairs(rng, n, m - n + 1) if n > 1 else [])
    rng.shuffle(edges)
    return _weighted(rng, edges, 1, hi)


def _tests_mst(rng: random.Random) -> list[Test]:
    return [
        ("edge", "Одна вершина", "1 0\n"),
        ("edge", "Кратные рёбра и петля", _graph(2, [(1, 2, 9), (1, 1, 1), (2, 1, 4)])),
        (
            "easy",
            "Все веса равны",
            _graph(4, [(1, 2, 3), (2, 3, 3), (3, 4, 3), (4, 1, 3), (1, 3, 3)]),
        ),
        (
            "medium",
            "Случайный граф, n = 1000",
            _graph(1000, _connected(rng, 1000, 4000, 1000)),
        ),
        (
            "medium",
            "Большие веса: сумма больше 2^31",
            _graph(50, _connected(rng, 50, 200, 10**9)),
        ),
        (
            "killer",
            "Случайный граф, n = 20 000",
            _graph(N_MAX, _connected(rng, N_MAX, M_MAX, 10**9)),
        ),
    ]


def _tests_bottleneck(rng: random.Random) -> list[Test]:
    split = _connected(rng, 500, 1500, 10**6) + [
        (u + 500, v + 500, w) for u, v, w in _connected(rng, 500, 1500, 10**6)
    ]
    return [
        ("edge", "Один город", "1 0\n"),
        ("edge", "Две части без дороги между ними", _graph(4, [(1, 2, 3), (3, 4, 1)])),
        (
            "easy",
            "Дешёвый обход дорогой дороги",
            _graph(3, [(1, 3, 100), (1, 2, 5), (2, 3, 6)]),
        ),
        (
            "medium",
            "Случайный граф, n = 1000",
            _graph(1000, _connected(rng, 1000, 4000, 10**6)),
        ),
        ("medium", "Два больших острова", _graph(1000, split)),
        (
            "killer",
            "Случайный граф, n = 20 000",
            _graph(N_MAX, _connected(rng, N_MAX, M_MAX, 10**9)),
        ),
    ]


KRUSKAL_PY = """\
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    edges = sorted(
        (int(data[4 + 3 * i]), int(data[2 + 3 * i]), int(data[3 + 3 * i]))
        for i in range(m)
    )
    parent = list(range(n + 1))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    total, heaviest, joined = 0, 0, 0
    for w, u, v in edges:
        a, b = find(u), find(v)
        if a != b:
            parent[a] = b
            total += w
            heaviest = w
            joined += 1
    print(%s)


main()
"""

KRUSKAL_CPP = """\
#include <algorithm>
#include <iostream>
#include <numeric>
#include <tuple>
#include <vector>

std::vector<int> parent;

int find(int x) {
    while (parent[x] != x) {
        parent[x] = parent[parent[x]];
        x = parent[x];
    }
    return x;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::tuple<long long, int, int>> edges(m);
    for (auto& [w, u, v] : edges) {
        std::cin >> u >> v >> w;
    }
    std::sort(edges.begin(), edges.end());
    parent.resize(n + 1);
    std::iota(parent.begin(), parent.end(), 0);
    long long total = 0, heaviest = 0;
    int joined = 0;
    for (auto [w, u, v] : edges) {
        int a = find(u), b = find(v);
        if (a != b) {
            parent[a] = b;
            total += w;
            heaviest = w;
            ++joined;
        }
    }
    std::cout << %s << "\\n";
    return 0;
}
"""

PRACTICES["mst"] = [
    {
        "title": "Вес минимального остова",
        "statement": """\
Дан связный неориентированный взвешенный граф. Найдите суммарный вес минимального
остовного дерева — набора из $n - 1$ рёбер, связывающего все вершины, с наименьшей
суммой весов.

Подойдут алгоритм Прима с кучей или алгоритм Крускала с системой непересекающихся
множеств.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — ребро $u$ $v$ $w$
($1 \\le u, v \\le n$, $1 \\le w \\le 10^9$). Граф связен, возможны петли
и кратные рёбра.

### Формат вывода

Одно число — вес минимального остова.
""",
        "examples": [
            ("4 5\n1 2 1\n2 3 2\n3 4 3\n4 1 4\n1 3 5\n", "6\n"),
            ("2 2\n1 2 7\n2 1 3\n", "3\n"),
        ],
        "tests": _tests_mst,
        "python": KRUSKAL_PY % "total",
        "cpp": KRUSKAL_CPP % "total",
    },
    {
        "title": "Самая длинная дорога",
        "statement": """\
Нужно связать дорогами все $n$ городов, выбирая дороги из списка кандидатов. Строители
хотят, чтобы самая длинная выбранная дорога была как можно короче. Найдите её длину.

Подсказка: в минимальном остовном дереве самое тяжёлое ребро — наименьшее возможное
среди всех остовов.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — дорога $u$ $v$ $w$
($1 \\le u, v \\le n$, $1 \\le w \\le 10^9$).

### Формат вывода

Длина самой длинной дороги в оптимальном наборе. Если связать все города нельзя,
выведите $-1$. Для одного города ответ $0$.
""",
        "examples": [
            ("4 5\n1 2 10\n2 3 4\n3 4 8\n1 4 6\n1 3 9\n", "8\n"),
            ("3 1\n1 2 5\n", "-1\n"),
        ],
        "tests": _tests_bottleneck,
        "python": KRUSKAL_PY % "heaviest if joined == n - 1 else -1",
        "cpp": KRUSKAL_CPP % "(joined == n - 1 ? heaviest : -1)",
    },
]


def _tests_bipartite(rng: random.Random) -> list[Test]:
    odd = _bipartite(rng, N_MAX, M_MAX - 1)
    return [
        ("edge", "Одна вершина", "1 0\n"),
        ("edge", "Петля", _graph(2, [(1, 2), (2, 2)])),
        (
            "easy",
            "Цикл из пяти вершин",
            _graph(5, [(1, 2), (2, 3), (3, 4), (4, 5), (5, 1)]),
        ),
        (
            "easy",
            "Несколько компонент, одна с нечётным циклом",
            _graph(7, [(1, 2), (3, 4), (5, 6), (6, 7), (7, 5)]),
        ),
        (
            "medium",
            "Двудольный граф, n = 1000",
            _graph(1000, _bipartite(rng, 1000, 3000)),
        ),
        (
            "killer",
            "Большой двудольный граф и одно лишнее ребро",
            _graph(N_MAX, odd + [_same_side(odd)]),
        ),
    ]


def _same_side(edges: list[tuple[int, int]]) -> tuple[int, int]:
    """An edge closing an odd cycle: two vertices joined through one middle vertex."""
    u, v = edges[0]
    for a, b in edges[1:]:
        if v in (a, b) and u not in (a, b):
            return (u, b if a == v else a)
    raise ValueError("no path of two edges")


def _tests_topo(rng: random.Random) -> list[Test]:
    return [
        ("edge", "Без зависимостей", "4 0\n"),
        ("edge", "Взаимная зависимость", _graph(3, [(1, 2), (2, 1)])),
        ("easy", "Несколько вариантов порядка", _graph(5, [(3, 1), (5, 2), (4, 2)])),
        ("medium", "Ациклический граф, n = 1000", _graph(1000, _dag(rng, 1000, 3000))),
        (
            "medium",
            "Цикл в глубине графа",
            _graph(6, [(1, 2), (2, 3), (3, 4), (4, 2), (5, 6)]),
        ),
        (
            "killer",
            "Ациклический граф, n = 20 000",
            _graph(N_MAX, _dag(rng, N_MAX, M_MAX)),
        ),
    ]


def _tests_island(rng: random.Random) -> list[Test]:
    def field(n: int, m: int, land: float) -> str:
        rows = [
            "".join("#" if rng.random() < land else "." for _ in range(m))
            for _ in range(n)
        ]
        return "\n".join([f"{n} {m}", *rows]) + "\n"

    return [
        ("edge", "Одна вода", "2 3\n...\n...\n"),
        ("edge", "Клетки касаются углами", "3 3\n#.#\n.#.\n#.#\n"),
        ("easy", "Остров изогнут", "4 5\n###..\n..#.#\n###.#\n#...#\n"),
        ("medium", "Случайная карта 100 × 100", field(100, 100, 0.55)),
        ("killer", "Сплошная суша 300 × 300", field(300, 300, 1.1)),
        ("killer", "Случайная карта 300 × 300", field(300, 300, 0.6)),
    ]


def _tests_knight(_: random.Random) -> list[Test]:
    return [
        ("edge", "Конь уже на месте", "8\n3 3 3 3\n"),
        ("edge", "До клетки не добраться", "3\n1 1 2 2\n"),
        ("easy", "Соседняя клетка", "8\n4 4 4 5\n"),
        ("easy", "Угол доски 4 × 4", "4\n1 1 2 2\n"),
        ("medium", "Из угла в угол, n = 50", "50\n1 1 50 50\n"),
        ("killer", "Из угла в угол, n = 250", "250\n1 250 250 1\n"),
    ]


PRACTICES["kr1"] = [
    {
        "title": "Двудольный граф",
        "statement": """\
Дан неориентированный граф. Можно ли раскрасить его вершины в два цвета так, чтобы концы
каждого ребра были разного цвета?

Граф двудольный тогда и только тогда, когда в нём нет цикла нечётной длины.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — ребро $u$ $v$ ($1 \\le u, v \\le n$).

### Формат вывода

`YES`, если граф двудольный, иначе `NO`.
""",
        "examples": [
            ("4 4\n1 2\n2 3\n3 4\n4 1\n", "YES\n"),
            ("3 3\n1 2\n2 3\n3 1\n", "NO\n"),
        ],
        "tests": _tests_bipartite,
        "python": """\
import sys
from collections import deque


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        adj[u].append(v)
        adj[v].append(u)
    color = [-1] * (n + 1)
    for s in range(1, n + 1):
        if color[s] != -1:
            continue
        color[s] = 0
        queue = deque([s])
        while queue:
            u = queue.popleft()
            for v in adj[u]:
                if color[v] == -1:
                    color[v] = 1 - color[u]
                    queue.append(v)
                elif color[v] == color[u]:
                    print("NO")
                    return
    print("YES")


main()
""",
        "cpp": """\
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<int>> adj(n + 1);
    for (int i = 0; i < m; ++i) {
        int u, v;
        std::cin >> u >> v;
        adj[u].push_back(v);
        adj[v].push_back(u);
    }
    std::vector<int> color(n + 1, -1);
    for (int s = 1; s <= n; ++s) {
        if (color[s] != -1) {
            continue;
        }
        color[s] = 0;
        std::queue<int> q;
        q.push(s);
        while (!q.empty()) {
            int u = q.front();
            q.pop();
            for (int v : adj[u]) {
                if (color[v] == -1) {
                    color[v] = 1 - color[u];
                    q.push(v);
                } else if (color[v] == color[u]) {
                    std::cout << "NO\\n";
                    return 0;
                }
            }
        }
    }
    std::cout << "YES\\n";
    return 0;
}
""",
    },
    {
        "title": "Порядок прохождения курсов",
        "statement": """\
В учебном плане $n$ курсов и $m$ требований вида «курс $u$ нужно пройти раньше
курса $v$». Найдите порядок прохождения всех курсов, при котором выполнены все
требования. Если подходящих порядков несколько, выведите лексикографически
наименьший: на каждом шаге берите доступный курс с наименьшим номером.

### Формат ввода

"""
        + GRAPH_INPUT
        + """В каждой из следующих $m$ строк — требование $u$ $v$
($1 \\le u, v \\le n$).

### Формат вывода

$n$ номеров курсов через пробел. Если порядка не существует, выведите $-1$.
""",
        "examples": [
            ("4 3\n2 1\n4 3\n2 4\n", "2 1 4 3\n"),
            ("2 2\n1 2\n2 1\n", "-1\n"),
        ],
        "tests": _tests_topo,
        "python": """\
import heapq
import sys


def main():
    data = sys.stdin.buffer.read().split()
    n, m = int(data[0]), int(data[1])
    adj = [[] for _ in range(n + 1)]
    indeg = [0] * (n + 1)
    for i in range(m):
        u, v = int(data[2 + 2 * i]), int(data[3 + 2 * i])
        adj[u].append(v)
        indeg[v] += 1
    heap = [v for v in range(1, n + 1) if indeg[v] == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        u = heapq.heappop(heap)
        order.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(heap, v)
    print(" ".join(map(str, order)) if len(order) == n else -1)


main()
""",
        "cpp": """\
#include <functional>
#include <iostream>
#include <queue>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    std::cin >> n >> m;
    std::vector<std::vector<int>> adj(n + 1);
    std::vector<int> indeg(n + 1, 0);
    for (int i = 0; i < m; ++i) {
        int u, v;
        std::cin >> u >> v;
        adj[u].push_back(v);
        ++indeg[v];
    }
    std::priority_queue<int, std::vector<int>, std::greater<int>> heap;
    for (int v = 1; v <= n; ++v) {
        if (indeg[v] == 0) {
            heap.push(v);
        }
    }
    std::vector<int> order;
    while (!heap.empty()) {
        int u = heap.top();
        heap.pop();
        order.push_back(u);
        for (int v : adj[u]) {
            if (--indeg[v] == 0) {
                heap.push(v);
            }
        }
    }
    if (static_cast<int>(order.size()) < n) {
        std::cout << -1 << "\\n";
        return 0;
    }
    for (int i = 0; i < n; ++i) {
        std::cout << order[i] << (i + 1 < n ? " " : "\\n");
    }
    return 0;
}
""",
    },
    {
        "title": "Самый большой остров",
        "statement": """\
Карта моря — таблица из $n$ строк и $m$ столбцов. `#` — суша, `.` — вода. Две клетки
суши принадлежат одному острову, если у них есть общая сторона. Касание углами не
считается.
Найдите площадь самого большого острова — число его клеток.

### Формат ввода

В первой строке — числа $n$ и $m$ ($1 \\le n, m \\le 300$). В следующих $n$ строках —
по $m$ символов `#` и `.` без пробелов.

### Формат вывода

Одно число — площадь самого большого острова или $0$, если суши нет.
""",
        "examples": [
            ("3 4\n##..\n.#.#\n...#\n", "3\n"),
            ("1 5\n#.###\n", "3\n"),
        ],
        "tests": _tests_island,
        "python": """\
import sys


def main():
    data = sys.stdin.read().split()
    n, m = int(data[0]), int(data[1])
    land = [[c == "#" for c in row] for row in data[2:]]
    best = 0
    for i in range(n):
        for j in range(m):
            if not land[i][j]:
                continue
            land[i][j] = False
            stack = [(i, j)]
            area = 0
            while stack:
                x, y = stack.pop()
                area += 1
                for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= a < n and 0 <= b < m and land[a][b]:
                        land[a][b] = False
                        stack.append((a, b))
            best = max(best, area)
    print(best)


main()
""",
        "cpp": """\
#include <algorithm>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

int main() {
    int n, m;
    std::cin >> n >> m;
    std::vector<std::string> land(n);
    for (auto& row : land) {
        std::cin >> row;
    }
    const int dx[] = {1, -1, 0, 0};
    const int dy[] = {0, 0, 1, -1};
    int best = 0;
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j < m; ++j) {
            if (land[i][j] != '#') {
                continue;
            }
            land[i][j] = '.';
            std::vector<std::pair<int, int>> stack{{i, j}};
            int area = 0;
            while (!stack.empty()) {
                auto [x, y] = stack.back();
                stack.pop_back();
                ++area;
                for (int k = 0; k < 4; ++k) {
                    int a = x + dx[k], b = y + dy[k];
                    if (a >= 0 && a < n && b >= 0 && b < m && land[a][b] == '#') {
                        land[a][b] = '.';
                        stack.push_back({a, b});
                    }
                }
            }
            best = std::max(best, area);
        }
    }
    std::cout << best << "\\n";
    return 0;
}
""",
    },
    {
        "title": "Ход конём",
        "statement": """\
Шахматный конь стоит на клетке $(x_1, y_1)$ доски $n \\times n$. За какое наименьшее
число ходов он попадёт на клетку $(x_2, y_2)$? Выходить за край доски нельзя.

### Формат ввода

В первой строке — число $n$ ($1 \\le n \\le 250$). Во второй — числа
$x_1$, $y_1$, $x_2$, $y_2$ ($1 \\le x_i, y_i \\le n$).

### Формат вывода

Одно число — наименьшее число ходов или $-1$, если попасть на клетку нельзя.
""",
        "examples": [("8\n1 1 8 8\n", "6\n"), ("5\n1 1 2 3\n", "1\n")],
        "tests": _tests_knight,
        "python": """\
from collections import deque

MOVES = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))


def main():
    n = int(input())
    x1, y1, x2, y2 = (int(x) - 1 for x in input().split())
    dist = [[-1] * n for _ in range(n)]
    dist[x1][y1] = 0
    queue = deque([(x1, y1)])
    while queue:
        x, y = queue.popleft()
        for dx, dy in MOVES:
            a, b = x + dx, y + dy
            if 0 <= a < n and 0 <= b < n and dist[a][b] == -1:
                dist[a][b] = dist[x][y] + 1
                queue.append((a, b))
    print(dist[x2][y2])


main()
""",
        "cpp": """\
#include <iostream>
#include <queue>
#include <utility>
#include <vector>

int main() {
    int n, x1, y1, x2, y2;
    std::cin >> n >> x1 >> y1 >> x2 >> y2;
    const int dx[] = {1, 2, -1, -2, 1, 2, -1, -2};
    const int dy[] = {2, 1, 2, 1, -2, -1, -2, -1};
    std::vector<std::vector<int>> dist(n + 1, std::vector<int>(n + 1, -1));
    dist[x1][y1] = 0;
    std::queue<std::pair<int, int>> q;
    q.push({x1, y1});
    while (!q.empty()) {
        auto [x, y] = q.front();
        q.pop();
        for (int k = 0; k < 8; ++k) {
            int a = x + dx[k], b = y + dy[k];
            if (a >= 1 && a <= n && b >= 1 && b <= n && dist[a][b] == -1) {
                dist[a][b] = dist[x][y] + 1;
                q.push({a, b});
            }
        }
    }
    std::cout << dist[x2][y2] << "\\n";
    return 0;
}
""",
    },
]

DEFAULTS = {"starred": False, "time_ms": 2000, "memory_mb": 256, "max_score": 10}


_BLOCK = ("#", "-", "*", "|", "$$", "```")


def unwrap(text: str) -> str:
    """Join lines wrapped inside a paragraph: the statement renders a single newline
    as a line break, and the sources are wrapped for the line length only."""
    out: list[str] = []
    for line in text.split("\n"):
        prev = out[-1] if out else ""
        if (
            line
            and prev
            and not line.startswith(_BLOCK)
            and not prev.startswith(_BLOCK)
            and not line[0].isdigit()
        ):
            out[-1] = f"{prev} {line}"
        else:
            out.append(line)
    return "\n".join(out)


def tasks(key: str) -> list[dict[str, Any]]:
    """Tasks of a practice with defaults and generated test inputs (fixed seed)."""
    out = []
    for i, task in enumerate(PRACTICES[key]):
        rng = random.Random(f"{key}-{i}")
        statement = unwrap(task["statement"])
        out.append(
            {**DEFAULTS, **task, "statement": statement, "tests": task["tests"](rng)}
        )
    return out


# --- student works: (login, practice, task number, lang, source, days ago) --------

WORKS: list[tuple[str, str, int, str, str, int]] = [
    (
        "asd01",
        "bfs",
        1,
        "python",
        """\
import sys

data = sys.stdin.read().split()
n, m = int(data[0]), int(data[1])
p = list(range(n + 1))


def root(x):
    while p[x] != x:
        p[x] = p[p[x]]
        x = p[x]
    return x


k = n
for i in range(m):
    a, b = root(int(data[2 + 2 * i])), root(int(data[3 + 2 * i]))
    if a != b:
        p[a] = b
        k -= 1
print(k)
""",
        6,
    ),
    (
        "asd02",
        "bfs",
        1,
        "cpp",
        """\
#include <iostream>
#include <stack>
#include <vector>
using namespace std;

int main() {
    int n, m;
    cin >> n >> m;
    vector<vector<int>> g(n + 1);
    for (int i = 0; i < m; i++) {
        int a, b;
        cin >> a >> b;
        g[a].push_back(b);
        g[b].push_back(a);
    }
    vector<int> used(n + 1);
    int ans = 0;
    for (int i = 1; i <= n; i++) {
        if (used[i]) continue;
        ans++;
        stack<int> st;
        st.push(i);
        used[i] = 1;
        while (!st.empty()) {
            int v = st.top();
            st.pop();
            for (int to : g[v])
                if (!used[to]) {
                    used[to] = 1;
                    st.push(to);
                }
        }
    }
    cout << ans << endl;
}
""",
        5,
    ),
    (
        "asd05",
        "bfs",
        1,
        "python",
        """\
n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b = map(int, input().split())
    g[a].append(b)
    g[b].append(a)
used = [False] * (n + 1)


def dfs(v):
    used[v] = True
    for u in g[v]:
        if not used[u]:
            dfs(u)


cnt = 0
for v in range(1, n + 1):
    if not used[v]:
        dfs(v)
        cnt += 1
print(cnt)
""",
        4,
    ),
    (
        "asd07",
        "bfs",
        1,
        "python",
        """\
n, m = map(int, input().split())
# each edge joins two parts
print(max(n - m, 1))
""",
        2,
    ),
    (
        "asd01",
        "bfs",
        2,
        "python",
        """\
import sys
from collections import deque

data = sys.stdin.read().split()
n, m, s, t = map(int, data[:4])
g = [[] for _ in range(n + 1)]
for i in range(m):
    a, b = int(data[4 + 2 * i]), int(data[5 + 2 * i])
    g[a].append(b)
    g[b].append(a)
d = [-1] * (n + 1)
d[s] = 0
q = deque([s])
while q:
    v = q.popleft()
    for u in g[v]:
        if d[u] < 0:
            d[u] = d[v] + 1
            q.append(u)
print(d[t])
""",
        5,
    ),
    (
        "asd03",
        "bfs",
        2,
        "python",
        """\
import sys

data = sys.stdin.read().split()
n, m, s, t = map(int, data[:4])
g = [[] for _ in range(n + 1)]
for i in range(m):
    a, b = int(data[4 + 2 * i]), int(data[5 + 2 * i])
    g[a].append(b)
    g[b].append(a)
# depth of the first visit in a depth-first walk
d = [-1] * (n + 1)
d[s] = 0
st = [s]
while st:
    v = st.pop()
    for u in g[v]:
        if d[u] < 0:
            d[u] = d[v] + 1
            st.append(u)
print(d[t])
""",
        3,
    ),
    (
        "asd04",
        "dijkstra",
        1,
        "cpp",
        """\
#include <climits>
#include <iostream>
#include <set>
#include <vector>
using namespace std;
typedef long long ll;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(0);
    int n, m;
    cin >> n >> m;
    vector<vector<pair<int, ll>>> g(n + 1);
    for (int i = 0; i < m; i++) {
        int a, b;
        ll w;
        cin >> a >> b >> w;
        g[a].push_back({b, w});
        g[b].push_back({a, w});
    }
    const ll INF = LLONG_MAX;
    vector<ll> d(n + 1, INF);
    set<pair<ll, int>> q;
    d[1] = 0;
    q.insert({0, 1});
    while (!q.empty()) {
        int v = q.begin()->second;
        q.erase(q.begin());
        for (auto [u, w] : g[v])
            if (d[v] + w < d[u]) {
                q.erase({d[u], u});
                d[u] = d[v] + w;
                q.insert({d[u], u});
            }
    }
    for (int i = 1; i <= n; i++) cout << (d[i] == INF ? -1 : d[i]) << ' ';
    cout << '\\n';
}
""",
        4,
    ),
    (
        "asd06",
        "dijkstra",
        1,
        "python",
        """\
n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b, w = map(int, input().split())
    g[a].append((b, w))
    g[b].append((a, w))
INF = 10**18
d = [INF] * (n + 1)
d[1] = 0
done = [False] * (n + 1)
for _ in range(n):
    v = -1
    for i in range(1, n + 1):
        if not done[i] and (v == -1 or d[i] < d[v]):
            v = i
    if d[v] == INF:
        break
    done[v] = True
    for u, w in g[v]:
        d[u] = min(d[u], d[v] + w)
print(*[x if x < INF else -1 for x in d[1:]])
""",
        3,
    ),
    (
        "asd08",
        "dijkstra",
        1,
        "python",
        """\
from collections import deque

n, m = map(int, input().split())
g = [[] for _ in range(n + 1)]
for _ in range(m):
    a, b, w = map(int, input().split())
    g[a].append((b, w))
    g[b].append((a, w))
d = [-1] * (n + 1)
d[1] = 0
q = deque([1])
while q:
    v = q.popleft()
    for u, w in g[v]:
        if d[u] == -1:
            d[u] = d[v] + w
            q.append(u)
print(*d[1:])
""",
        1,
    ),
]


# --- local self-check --------------------------------------------------------


def _check() -> None:
    assert unwrap("a\nb\n\n### H\nc\n$$\nx\n$$") == "a b\n\n### H\nc\n$$\nx\n$$"
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    def run(cmd: list[str], stdin: str) -> str:
        res = subprocess.run(
            cmd, input=stdin, capture_output=True, text=True, timeout=60, check=False
        )
        return res.stdout if res.returncode == 0 else f"<{res.returncode}>"

    tmp = Path(tempfile.mkdtemp())
    for key in PRACTICES:
        for i, task in enumerate(tasks(key), 1):
            src = tmp / f"{key}{i}.py"
            src.write_text(task["python"])
            exe = tmp / f"{key}{i}"
            (tmp / f"{key}{i}.cpp").write_text(task["cpp"])
            subprocess.run(
                ["g++", "-O2", "-std=c++17", "-o", exe, tmp / f"{key}{i}.cpp"],
                check=True,
            )
            cases = [("example", "", inp) for inp, _ in task["examples"]]
            cases += task["tests"]
            for _, label, inp in cases:
                py = run([sys.executable, str(src)], inp)
                cpp = run([str(exe)], inp)
                assert py.split() == cpp.split(), (key, i, label, py[:80], cpp[:80])
            for inp, out in task["examples"]:
                assert run([str(exe)], inp) == out, (key, i, inp)
            answers = [run([str(exe)], inp).strip()[:30] for _, _, inp in task["tests"]]
            print(f"{key} {i} {task['title']}: {len(cases)} tests ok, {answers}")
    # works: how many tests each passes (verdict shape for the demo)
    for login, key, number, lang, source, _ in WORKS:
        task = tasks(key)[number - 1]
        ext = "py" if lang == "python" else "cpp"
        src = tmp / f"work_{login}_{key}{number}.{ext}"
        src.write_text(source)
        if lang == "cpp":
            exe = src.with_suffix("")
            subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, src], check=True)
            cmd = [str(exe)]
        else:
            cmd = [sys.executable, str(src)]
        ref = tmp / f"{key}{number}"
        ok = 0
        cases = [inp for inp, _ in task["examples"]] + [t[2] for t in task["tests"]]
        for inp in cases:
            try:
                got = run(cmd, inp)
            except subprocess.TimeoutExpired:
                got = "<TLE>"
            ok += got.split() == run([str(ref)], inp).split()
        print(f"work {login} {key} {number}: {ok}/{len(cases)}")


if __name__ == "__main__":
    _check()
