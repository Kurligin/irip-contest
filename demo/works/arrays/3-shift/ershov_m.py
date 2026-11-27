n, k = map(int, input().split())
a = list(map(int, input().split()))
res = []
for i in range(n):
    res.append(a[(i - k) % n])
print(*res)
