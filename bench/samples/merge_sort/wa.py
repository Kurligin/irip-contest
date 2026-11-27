def merge_sort(a):
    if len(a) <= 1:
        return a
    m = len(a) // 2
    left = merge_sort(a[:m])
    right = merge_sort(a[m:])
    res = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] < right[j]:
            res.append(left[i])
            i += 1
        elif right[j] < left[i]:
            res.append(right[j])
            j += 1
        else:  # equal elements: one copy is kept, both pointers move
            res.append(left[i])
            i += 1
            j += 1
    res.extend(left[i:])
    res.extend(right[j:])
    return res


n = int(input())
a = list(map(int, input().split()))
print(*merge_sort(a))
