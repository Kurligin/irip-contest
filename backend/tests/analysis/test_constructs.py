from app.analysis.constructs import CATALOG, Construct, detect_constructs

PY_ONLY = {"comprehension", "dict_set", "slicing"}
CPP_ONLY = {"pointer", "stl_container", "goto"}

PY_ALL = """\
import heapq
from collections import deque


class Stack:
    def push(self, x):
        self.items.append(x)


def fact(n):
    return 1 if n <= 1 else n * fact(n - 1)


a = [int(t) for t in input().split()]
seen = {}
for x in a[1:]:
    seen[x] = True
i = 0
while i < 3:
    i += 1
try:
    key = lambda v: -v
    print(sorted(a, key=key))
except ValueError:
    raise
"""

CPP_ALL = """\
#include <iostream>
#include <vector>
#include <algorithm>
using namespace std;

class Point {
    int x;
};

int fact(int n) { return n <= 1 ? 1 : n * fact(n - 1); }

int main() {
    vector<int> a(3);
    int *p = &a[0];
    for (int i = 0; i < 3; i++) cin >> a[i];
    int k = 0;
    while (k < 3) k++;
    sort(a.begin(), a.end());
    auto neg = [](int v) { return -v; };
    try {
        throw neg(*p);
    } catch (int e) {
        goto end;
    }
end:
    return 0;
}
"""


def ids(found: list[Construct]) -> set[str]:
    return {c.id for c in found}


def test_catalog_ids_found_in_python() -> None:
    expected = set(CATALOG) - CPP_ONLY
    assert expected <= ids(detect_constructs("python", PY_ALL))


def test_catalog_ids_found_in_cpp() -> None:
    expected = set(CATALOG) - PY_ONLY
    assert expected <= ids(detect_constructs("cpp", CPP_ALL))


def test_catalog_labels_are_russian() -> None:
    assert all(label and label[0].isalpha() for label in CATALOG.values())
    assert CATALOG["builtin_sort"] == "встроенная сортировка"


def test_py_recursion() -> None:
    source = """\
def total(n):
    if n == 0:
        return 0
    return n + total(n - 1)


print(total(int(input())))
"""
    found = detect_constructs("python", source)
    assert [c for c in found if c.id == "recursion"] == [Construct("recursion", 4)]
    assert Construct("function", 1) in found


def test_py_method_recursion_through_self() -> None:
    source = """\
class Tree:
    def size(self, node):
        return 0 if node is None else 1 + self.size(node.left)
"""
    found = detect_constructs("python", source)
    assert Construct("recursion", 3) in found


def test_py_sorted_and_comprehension() -> None:
    source = """\
a = list(map(int, input().split()))
b = sorted(a)
squares = [x * x for x in b]
a.sort()
"""
    found = detect_constructs("python", source)
    assert [c for c in found if c.id == "builtin_sort"] == [
        Construct("builtin_sort", 2),
        Construct("builtin_sort", 4),
    ]
    assert Construct("comprehension", 3) in found
    assert Construct("call:sorted", 2) in found
    assert Construct("call:sort", 4) in found


def test_py_own_function_named_sort_is_not_builtin() -> None:
    # only the list method .sort() is built in; sort(a) calls the student's function
    source = """\
def sort(a):
    return a


print(sort([2, 1]))
"""
    found = detect_constructs("python", source)
    assert "builtin_sort" not in ids(found)
    assert Construct("call:sort", 5) in found


def test_py_imports() -> None:
    source = "import os.path, heapq\nfrom math import sqrt\nfrom . import local\n"
    found = detect_constructs("python", source)
    found = [c for c in found if c.id.startswith("import:")]
    assert found == [
        Construct("import:heapq", 1),
        Construct("import:os.path", 1),
        Construct("import:math", 2),
    ]


def test_cpp_vector_and_sort() -> None:
    source = """\
#include <iostream>
#include <vector>
#include <algorithm>
using namespace std;

int main() {
    int n;
    cin >> n;
    vector<int> a(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    std::sort(a.begin(), a.end());
    cout << a[0] << endl;
}
"""
    found = detect_constructs("cpp", source)
    assert Construct("import:vector", 2) in found
    assert Construct("import:algorithm", 3) in found
    assert [c for c in found if c.id == "stl_container"] == [
        Construct("stl_container", 9)
    ]
    assert [c for c in found if c.id == "builtin_sort"] == [
        Construct("builtin_sort", 11)
    ]
    assert Construct("call:sort", 11) in found


def test_cpp_pointer_and_goto() -> None:
    source = """\
int main() {
    int x = 5;
    int *p = &x;
    if (*p > 0) goto done;
    x = 0;
done:
    return 0;
}
"""
    found = detect_constructs("cpp", source)
    assert [c for c in found if c.id == "pointer"] == [
        Construct("pointer", 3),
        Construct("pointer", 4),
    ]
    assert [c for c in found if c.id == "goto"] == [Construct("goto", 4)]


def test_cpp_main_is_not_a_function() -> None:
    # main is required in every C++ program, so it is not the "functions" topic
    found = detect_constructs("cpp", "int main() { return 0; }\n")
    assert "function" not in ids(found)


def test_cpp_recursion() -> None:
    source = "int f(int n) {\n    return n ? f(n - 1) : 0;\n}\n"
    found = detect_constructs("cpp", source)
    assert Construct("recursion", 2) in found
    assert Construct("function", 1) in found


def test_constructs_sorted_by_line_without_duplicates() -> None:
    found = detect_constructs("python", "for i in range(2): pass\nfor j in []: pass\n")
    assert found == sorted(set(found), key=lambda c: (c.line, c.id))


def test_syntax_error_returns_empty() -> None:
    assert detect_constructs("python", "def f(:\n    pass\n") == []
    assert detect_constructs("cpp", "int main( {\n") == []
    assert detect_constructs("python", "x = 1\x00\n") == []
