n, s = map(int, input().split())
a = list(map(int, input().split()))
c = {}
for x in a:
    if x in c:
        c[x] += 1
    else:
        c[x] = 1
ans = 0
for x in c.keys():
    y = s - x
    if y in c:
        ans += c[x] * c[y]
print(ans // 2)
