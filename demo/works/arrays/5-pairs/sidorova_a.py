n, s = map(int, input().split())
a = sorted(map(int, input().split()))
i, j = 0, n - 1
ans = 0
while i < j:
    if a[i] + a[j] < s:
        i += 1
    elif a[i] + a[j] > s:
        j -= 1
    elif a[i] == a[j]:
        k = j - i + 1
        ans += k * (k - 1) // 2
        break
    else:
        ci = 1
        while i + ci < j and a[i + ci] == a[i]:
            ci += 1
        cj = 1
        while j - cj > i and a[j - cj] == a[j]:
            cj += 1
        ans += ci * cj
        i += ci
        j -= cj
print(ans)
