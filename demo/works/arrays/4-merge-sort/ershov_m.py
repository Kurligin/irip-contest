def sort_merge(arr):
    if len(arr) <= 1:
        return arr
    mid = len(arr) // 2
    left = sort_merge(arr[:mid])
    right = sort_merge(arr[mid:])
    out = []
    p = q = 0
    # сливаем две половины
    while p < len(left) and q < len(right):
        if left[p] <= right[q]:
            out.append(left[p])
            p += 1
        else:
            out.append(right[q])
            q += 1
    out.extend(left[p:])
    out.extend(right[q:])
    return out


n = int(input())
nums = list(map(int, input().split()))
print(*sort_merge(nums))
