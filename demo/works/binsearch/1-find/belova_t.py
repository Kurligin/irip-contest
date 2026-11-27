n = int(input())
arr = list(map(int, input().split()))
q = int(input())
zap = list(map(int, input().split()))
res = []
for x in zap:
    lo, hi = -1, n
    # бинпоиск левой границы
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if arr[mid] >= x:
            hi = mid
        else:
            lo = mid
    if hi < n and arr[hi] == x:
        res.append(hi + 1)
    else:
        res.append(-1)
print(*res)
