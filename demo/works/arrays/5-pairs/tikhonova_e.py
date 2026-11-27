n, s = map(int, input().split())
a = list(map(int, input().split()))
k = 0
for i in range(n):
    for j in range(i + 1, n):
        if a[i] + a[j] == s:
            k += 1
print(k)
