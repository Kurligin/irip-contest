n = int(input())
a = list(map(int, input().split()))
w = 1
while w < n:
    b = []
    for st in range(0, n, 2 * w):
        x = a[st:st + w]
        y = a[st + w:st + 2 * w]
        i = 0
        j = 0
        while i < len(x) and j < len(y):
            if x[i] <= y[j]:
                b.append(x[i])
                i += 1
            else:
                b.append(y[j])
                j += 1
        b.extend(x[i:])
        b.extend(y[j:])
    a = b
    w *= 2
print(*a)
