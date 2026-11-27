n = int(input())
a = list(map(int, input().split()))
mx = a[0]
pos = 0
for i in range(1, n):
    if a[i] > mx:
        mx = a[i]
        pos = i
print(mx, pos + 1)
