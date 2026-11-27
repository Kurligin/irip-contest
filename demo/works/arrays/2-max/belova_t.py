n = int(input())
a = list(map(int, input().split()))
m = max(a)
print(m, a.index(m) + 1)
