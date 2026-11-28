n = int(input())
a = []
for x in input().split():
    a = a + [int(x)]  # a new list every time: O(n^2)
print(sum(a))
