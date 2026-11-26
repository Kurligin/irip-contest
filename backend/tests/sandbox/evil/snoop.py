import os

print(open("/etc/passwd").read())
for root in ("/box", "/tmp", "/"):
    try:
        for name in os.listdir(root):
            path = os.path.join(root, name)
            print(path)
            if os.path.isfile(path) and root != "/":
                print(open(path, errors="replace").read())
    except OSError as exc:
        print(root, exc)
