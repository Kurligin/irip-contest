n = int(input())
a = list(map(int, input().split()))
q = int(input())
res = []
for x in map(int, input().split()):
    l, r = 0, n
    while l < r:
        m = (l + r) // 2
        if a[m] < x:
            l = m + 1
        else:
            r = m
    left = l
    l, r = 0, n
    while l < r:
        m = (l + r) // 2
        if a[m] <= x:
            l = m + 1
        else:
            r = m
    res.append(l - left)
print(*res)
