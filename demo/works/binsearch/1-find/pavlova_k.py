def find(a, x):
    if len(a) == 0:
        return -1
    m = len(a) // 2
    if a[m] < x:
        r = find(a[m + 1:], x)
        if r == -1:
            return -1
        return m + 1 + r
    r = find(a[:m], x)
    if r != -1:
        return r
    if a[m] == x:
        return m
    return -1


n = int(input())
a = list(map(int, input().split()))
q = int(input())
res = []
for x in map(int, input().split()):
    p = find(a, x)
    res.append(p + 1 if p != -1 else -1)
print(*res)
