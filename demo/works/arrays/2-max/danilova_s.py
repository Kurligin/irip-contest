n = int(input())
a = list(map(int, input().split()))
mx = 0
p = 0
for i in range(n):
    if a[i] > mx:
        mx = a[i]
        p = i + 1
print(mx, p)
