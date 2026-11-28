import os
import subprocess
import sys
from pathlib import Path

from app.analysis.similarity import (
    common_prints,
    find_similar,
    fingerprint,
    similarity,
)

BINSEARCH = """\
# binary search for x in a sorted array
n, x = map(int, input().split())
a = list(map(int, input().split()))
lo, hi = 0, n - 1
pos = -1
while lo <= hi:
    mid = (lo + hi) // 2
    if a[mid] == x:
        pos = mid
        break
    elif a[mid] < x:
        lo = mid + 1  # go right
    else:
        hi = mid - 1
print(pos)
"""

BINSEARCH_RENAMED = """\
cnt, target = map(int, input().split())
arr = list(map(int, input().split()))
left, right = 0, cnt - 1
answer = -1
# halving the range
while left <= right:
    m = (left + right) // 2
    if arr[m] == target:
        answer = m
        break
    elif arr[m] < target:  # the answer is to the right
        left = m + 1
    else:
        right = m - 1
print(answer)
"""

SUM_LOOP = """\
def read_numbers():
    n = int(input())
    parts = input().split()
    result = []
    for i in range(n):
        result.append(int(parts[i]))
    return result


def total(values):
    s = 0
    for v in values:
        s += v
    return s


print(total(read_numbers()))
"""

SUM_BUILTIN = """\
import sys


def main():
    data = sys.stdin.read().split()
    if not data:
        print(0)
        return
    count = int(data[0])
    numbers = [int(t) for t in data[1 : count + 1]]
    print(sum(numbers))


if __name__ == "__main__":
    main()
"""

CPP_SUM = """\
#include <iostream>
using namespace std;
int main() {
    int n; cin >> n;
    long long s = 0;
    for (int i = 0; i < n; i++) { int x; cin >> x; s += x; }
    cout << s << endl;
    return 0;
}
"""

CPP_SUM_REFORMATTED = """\
#include <iostream>
using namespace std;

int main()
{
    int n;
    cin >> n;
    long long s = 0;
    for (int i = 0; i < n; i++)
    {
        int x;
        cin >> x;
        s += x;
    }
    cout << s << endl;
    return 0;
}
"""

FACTORIAL = """\
def fact(k):
    if k <= 1:
        return 1
    return k * fact(k - 1)


print(fact(int(input())))
"""


def test_renamed_variables_still_similar() -> None:
    a = fingerprint("python", BINSEARCH)
    b = fingerprint("python", BINSEARCH_RENAMED)
    assert similarity(a, b) >= 0.9


def test_different_algorithms_low() -> None:
    a = fingerprint("python", SUM_LOOP)
    b = fingerprint("python", SUM_BUILTIN)
    assert similarity(a, b) < 0.5


def test_cpp_reordered_whitespace() -> None:
    a = fingerprint("cpp", CPP_SUM)
    b = fingerprint("cpp", CPP_SUM_REFORMATTED)
    assert similarity(a, b) == 1.0


def test_find_similar_pairs() -> None:
    subs = [
        (1, "python", BINSEARCH),
        (2, "python", SUM_LOOP),
        (3, "python", BINSEARCH_RENAMED),
        (4, "python", FACTORIAL),
    ]
    found = find_similar(subs, threshold=0.8)
    assert set(found) == {1, 2, 3, 4}
    assert [peer for peer, _ in found[1]] == [3]
    assert [peer for peer, _ in found[3]] == [1]
    assert found[1][0][1] == found[3][0][1] >= 0.9
    assert found[2] == []
    assert found[4] == []


def test_empty_source() -> None:
    empty = fingerprint("python", "")
    assert empty == frozenset()
    assert similarity(empty, fingerprint("python", BINSEARCH)) == 0.0
    assert similarity(empty, empty) == 0.0
    assert fingerprint("cpp", "   \n// only a comment\n") == frozenset()


def test_similarity_is_share_of_the_smaller_set() -> None:
    assert similarity(frozenset({1, 2, 3}), frozenset({2, 3, 4, 5, 6})) == 2 / 3


def test_threshold_is_inclusive() -> None:
    found = find_similar([(1, "cpp", CPP_SUM), (2, "cpp", CPP_SUM)], threshold=1.0)
    assert found == {1: [(2, 1.0)], 2: [(1, 1.0)]}


def test_other_languages_are_not_compared() -> None:
    found = find_similar([(1, "cpp", CPP_SUM), (2, "c", CPP_SUM)], threshold=0.0)
    assert found == {1: [], 2: []}


def test_unknown_language_does_not_raise() -> None:
    assert fingerprint("brainfuck-2000", BINSEARCH)


def test_fingerprint_same_in_every_process() -> None:
    # fingerprints may be stored and compared later, so no per-process str hash
    code = (
        "import sys; from app.analysis.similarity import fingerprint;"
        "print(sorted(fingerprint('python', sys.stdin.read())))"
    )
    backend = Path(__file__).parents[2]
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            input=BINSEARCH,
            capture_output=True,
            text=True,
            check=True,
            cwd=backend,
            env={**os.environ, "PYTHONHASHSEED": seed},
        ).stdout
        for seed in ("1", "2")
    }
    assert len(outputs) == 1


def test_common_prints_need_enough_works() -> None:
    prints = [frozenset({1, 2, 3})] * 4
    assert common_prints(prints) == frozenset()


def test_common_prints_are_shared_by_half_of_the_works() -> None:
    prints = [
        frozenset({1, 2, 10}),
        frozenset({1, 2, 11}),
        frozenset({1, 3, 12}),
        frozenset({1, 3, 13}),
        frozenset({1, 4, 14}),
    ]
    # 1 is in all five, 2 and 3 in two of five (under half), the rest in one
    assert common_prints(prints) == frozenset({1})
