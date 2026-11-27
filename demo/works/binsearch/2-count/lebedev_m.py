def first(a, x):
    l, r = 0, len(a) - 1
    res = -1
    while l <= r:
        m = (l + r) // 2
        if a[m] >= x:
            if a[m] == x:
                res = m
            r = m - 1
        else:
            l = m + 1
    return res


def last(a, x):
    l, r = 0, len(a) - 2
    res = -1
    while l <= r:
        m = (l + r) // 2
        if a[m] <= x:
            if a[m] == x:
                res = m
            l = m + 1
        else:
            r = m - 1
    return res


n = int(input())
a = list(map(int, input().split()))
q = int(input())
ans = []
for x in map(int, input().split()):
    f = first(a, x)
    if f == -1:
        ans.append(0)
    else:
        ans.append(last(a, x) - f + 1)
print(*ans)
