n = int(input())
line = input().split()
a = []
for x in line:
    a = a + [int(x)]
s = 0
for x in a:
    s += x
print(s)
