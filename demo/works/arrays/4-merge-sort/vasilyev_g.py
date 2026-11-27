def ms(a):
    if len(a) == 1:
        return a
    mid = len(a) // 2
    x = ms(a[:mid])
    y = ms(a[mid:])
    c = []
    i, j = 0, 0
    while i < len(x) and j < len(y):
        if x[i] < y[j]:
            c.append(x[i]); i += 1
        else:
            c.append(y[j]); j += 1
    return c + x[i:] + y[j:]

n = int(input())
a = list(map(int, input().split()))
print(*ms(a))
