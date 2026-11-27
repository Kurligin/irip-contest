n, s = map(int, input().split())
nums = list(map(int, input().split()))
d = {}
res = 0
for v in nums:
    # сколько было пар до этого
    if s - v in d:
        res += d[s - v]
    d[v] = d.get(v, 0) + 1
print(res)
