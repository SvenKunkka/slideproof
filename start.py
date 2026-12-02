"""Start or reuse this installation, without taking over the user's browser."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("SLIDEPROOF_PORT","18472"))
URL = f"http://127.0.0.1:{PORT}/"
DATA = Path(os.environ.get("SLIDEPROOF_DATA",Path.home()/"Library/Application Support/Slideproof"))
os.umask(0o077)
DATA.mkdir(parents=True,exist_ok=True)
def ready():
    try:
        with urllib.request.urlopen(URL+"api/info",timeout=1) as r:
            return json.load(r).get("product")=="Slideproof"
    except (OSError,ValueError):
        return False
if not ready():
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1",PORT))==0:
            sys.exit(f"端口 {PORT} 已被其他服务使用。请使用 SLIDEPROOF_PORT 指定空闲端口。")
    with (DATA/"service.log").open("ab") as log:
        child=subprocess.Popen([str(ROOT/".venv/bin/python"),str(ROOT/"server.py")],cwd=ROOT,
                              stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,close_fds=True)
    for _ in range(100):
        if ready(): break
        if child.poll() is not None: break
        time.sleep(.25)
    if not ready(): sys.exit("服务启动失败，请检查 "+str(DATA/"service.log"))
print(URL)

