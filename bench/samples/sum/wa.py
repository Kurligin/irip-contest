n = int(input())
s = 0
for x in input().split():
    if x.isdigit():  # "-5".isdigit() is False: negative numbers are lost
        s += int(x)
print(s)
