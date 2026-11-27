n = int(input())
arr = list(map(int, input().split()))
q = int(input())
otv = []
for t in map(int, input().split()):
    lo, hi = 0, n
    # левая граница
    while lo < hi:
        mid = (lo + hi) // 2
        if arr[mid] < t:
            lo = mid + 1
        else:
            hi = mid
    lft = lo
    lo, hi = 0, n
    # правая граница
    while lo < hi:
        mid = (lo + hi) // 2
        if arr[mid] <= t:
            lo = mid + 1
        else:
            hi = mid
    otv.append(lo - lft)
print(*otv)
