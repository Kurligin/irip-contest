n, s = map(int, input().split())
a = list(map(int, input().split()))
cnt = {}
ans = 0
for x in a:
    if s - x in cnt:
        ans += cnt[s - x]
    cnt[x] = cnt.get(x, 0) + 1
print(ans)
