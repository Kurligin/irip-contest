def first(a, x):
    lo, hi = 0, len(a)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    if lo < len(a) and a[lo] == x:
        return lo + 1
    return -1


def main():
    input()  # n: the array line is enough
    a = list(map(int, input().split()))
    input()  # q: the query line is enough
    xs = list(map(int, input().split()))
    print(*[first(a, x) for x in xs])


main()
