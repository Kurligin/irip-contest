n, k = map(int, input().split())
a = list(map(int, input().split()))
for i in range(k):
    if n > 0:
        last = a.pop()
        a.insert(0, last)
print(*a)
