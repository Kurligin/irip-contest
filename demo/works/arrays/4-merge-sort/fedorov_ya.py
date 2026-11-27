def merge(a, b):
    res = []
    while len(a) > 0 and len(b) > 0:
        if a[0] <= b[0]:
            res = res + [a.pop(0)]
        else:
            res = res + [b.pop(0)]
    return res + a + b


def sort(a):
    if len(a) < 2:
        return a
    m = len(a) // 2
    return merge(sort(a[:m]), sort(a[m:]))


n = int(input())
a = list(map(int, input().split()))
print(*sort(a))
