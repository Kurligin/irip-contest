def find(a, x):
    lo, hi = 0, len(a) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if a[mid] == x:  # any occurrence, not the first one
            return mid + 1
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def main():
    input()  # n: the array line is enough
    a = list(map(int, input().split()))
    input()  # q: the query line is enough
    xs = list(map(int, input().split()))
    print(*[find(a, x) for x in xs])


main()
