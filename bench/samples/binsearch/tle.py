n = int(input())
a = list(map(int, input().split()))
q = int(input())
res = []
for x in map(int, input().split()):
    ans = -1
    for i in range(n):  # linear search: O(n) per query
        if a[i] == x:
            ans = i + 1
            break
    res.append(ans)
print(*res)
