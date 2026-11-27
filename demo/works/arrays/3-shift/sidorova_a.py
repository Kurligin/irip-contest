n, k = map(int, input().split())
a = input().split()
if n > 0:
    k = k % n
    a = a[n - k:] + a[:n - k]
print(' '.join(a))
