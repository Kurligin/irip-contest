n, k = map(int, input().split())
a = list(map(int, input().split()))
k = k % n
b = a[-k:] + a[:-k]
print(*b)
