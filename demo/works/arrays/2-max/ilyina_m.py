n = int(input())
a = list(map(int, input().split()))
for i in range(n):
    if a[i] == max(a):
        print(a[i], i + 1)
        break
