n = int(input())
a = list(map(int, input().split()))
q = int(input())
xs = list(map(int, input().split()))
out = []
for x in xs:
    pos = -1
    for i in range(n):
        if a[i] == x:
            pos = i + 1
            break
    out.append(pos)
print(*out)
