t = int(input())
for _ in range(t):
    x = int(input())
    lo, hi = 0, 10 ** 9 + 1
    # ищем корень
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if mid * mid > x:
            hi = mid
        else:
            lo = mid
    print(lo)
