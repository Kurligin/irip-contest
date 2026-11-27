n, k = map(int, input().split())
arr = input().split()
if n != 0:
    k = k % n
    arr = arr[n - k:] + arr[:n - k]
# вывод
print(" ".join(arr))
