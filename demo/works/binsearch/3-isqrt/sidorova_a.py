q = int(input())
for _ in range(q):
    n = int(input())
    l, r = 0, 10 ** 9 + 1
    while r - l > 1:
        m = (l + r) // 2
        if m * m <= n:
            l = m
        else:
            r = m
    print(l)
