import socket

try:
    s = socket.create_connection(("1.1.1.1", 53), timeout=2)
    print("connected")
    s.close()
except OSError as exc:
    print("blocked", exc)
