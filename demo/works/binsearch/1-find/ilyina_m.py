n = int(input())
a = list(map(int, input().split()))
q = int(input())
b = list(map(int, input().split()))
res = []
for x in b:
    l = 0
    r = n - 1
    p = -1
    while l <= r:
        m = (l + r) // 2
        if a[m] == x:
            p = m + 1
            break
        elif a[m] < x:
            l = m + 1
        else:
            r = m - 1
    res.append(p)
print(*res)
