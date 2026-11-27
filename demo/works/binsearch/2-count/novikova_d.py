n = int(input())
a = list(map(int, input().split()))
q = int(input())
out = []
for x in map(int, input().split()):
    l, r = 0, n - 1
    f = -1
    while l <= r:
        m = (l + r) // 2
        if a[m] == x:
            f = m
            break
        if a[m] < x:
            l = m + 1
        else:
            r = m - 1
    if f == -1:
        out.append(0)
        continue
    i = f
    while i > 0 and a[i - 1] == x:
        i -= 1
    j = f
    while j < n - 1 and a[j + 1] == x:
        j += 1
    out.append(j - i + 1)
print(*out)
