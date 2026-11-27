n = int(input())
arr = list(map(int, input().split()))
m = arr[0]
idx = 0
# ищем максимум
for k in range(1, n):
    if arr[k] > m:
        m = arr[k]
        idx = k
print(m, idx + 1)
