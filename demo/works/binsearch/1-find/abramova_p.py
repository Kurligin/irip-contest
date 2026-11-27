n = int(input())
a = list(map(int, input().split()))
q = int(input())
qs = list(map(int, input().split()))
ans = []
for x in qs:
    l, r = -1, n
    while r - l > 1:
        m = (l + r) // 2
        if a[m] >= x:
            r = m
        else:
            l = m
    if r < n and a[r] == x:
        ans.append(r + 1)
    else:
        ans.append(-1)
print(*ans)
