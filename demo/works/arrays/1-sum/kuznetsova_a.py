cnt = int(input())
arr = list(map(int, input().split()))
summa = 0
# складываем все
for j in range(cnt):
    summa = summa + arr[j]
print(summa)
