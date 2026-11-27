import heapq

n = int(input())
a = list(map(int, input().split()))
heapq.heapify(a)
res = []
while a:
    res.append(heapq.heappop(a))
print(*res)
