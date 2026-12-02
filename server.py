import hashlib
import io
import json
import logging
import math
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Lock, Thread
from zipfile import BadZipFile

import olefile
from flask import Flask, abort, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from render import convert, to_png
from slides import build_native, read_presentation
from translation import NAMES, engine, route, translate

ROOT = Path(__file__).resolve().parent
STORE = Path(os.environ.get("SLIDEPROOF_DATA", Path.home()/"Library/Application Support/Slideproof"))
STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
PORT = int(os.environ.get("SLIDEPROOF_PORT", "18472"))
app = Flask(__name__, static_folder=str(ROOT/"static"))
app.config.update(MAX_CONTENT_LENGTH=65*1024**2, TRUSTED_HOSTS=["127.0.0.1","localhost"])
signal = Event()
preview_locks = [Lock() for _ in range(31)]

@contextmanager
def db():
    conn = sqlite3.connect(STORE/"projects.sqlite", timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def initialize():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS project(id TEXT PRIMARY KEY,name TEXT,source TEXT,targets TEXT,terms TEXT,model TEXT,created REAL);
        CREATE TABLE IF NOT EXISTS segment(project TEXT,lang TEXT,page INTEGER,id TEXT,src TEXT,links TEXT,
          text TEXT DEFAULT '',state TEXT DEFAULT 'pending',error TEXT DEFAULT '',size REAL,version INTEGER DEFAULT 0,
          PRIMARY KEY(project,lang,id));
        CREATE INDEX IF NOT EXISTS work ON segment(state,project,page);
        CREATE TABLE IF NOT EXISTS layout(project TEXT,lang TEXT,key TEXT,box TEXT,PRIMARY KEY(project,lang,key));
        UPDATE segment SET state='pending' WHERE state='running';
        """)
    Thread(target=worker, daemon=True, name="offline-translation").start()
    signal.set()

def worker():
    while True:
        try:
            with db() as c:
                row = c.execute("""SELECT s.*,p.source,p.terms FROM segment s JOIN project p ON p.id=s.project
                    WHERE state='pending' ORDER BY p.created,s.page,s.rowid LIMIT 1""").fetchone()
                if row:
                    c.execute("UPDATE segment SET state='running' WHERE project=? AND lang=? AND id=? AND version=? AND state='pending'",
                              (row["project"],row["lang"],row["id"],row["version"]))
            if not row:
                signal.wait(1)
                signal.clear()
                continue
            try:
                protected = json.loads(row["terms"]) + json.loads(row["links"])
                text = translate(row["src"], row["source"], row["lang"], protected)
                state, error = "done", ""
            except Exception as exc:
                state, text, error = "error", "", str(exc)[:400]
            with db() as c:
                c.execute("""UPDATE segment SET text=?,state=?,error=?,version=version+1
                    WHERE project=? AND lang=? AND id=? AND version=? AND state='running'""",
                    (text,state,error,row["project"],row["lang"],row["id"],row["version"]))
        except Exception:
            logging.exception("Translation worker")
            time.sleep(1)

@app.before_request
def same_origin():
    if request.method not in ("GET","HEAD","OPTIONS"):
        if request.headers.get("X-Slideproof") != "local" or request.headers.get("Origin") not in (None,request.host_url.rstrip("/")):
            abort(403)

@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "private, no-cache"
    return resp

@app.errorhandler(Exception)
def handle_error(exc):
    if isinstance(exc, HTTPException):
        msg = {404:"项目或页面不存在。",413:"文件超过 64 MB。",409:"内容已在其他窗口或后台更新，请重新打开当前页后编辑。"}
        return jsonify(error=msg.get(exc.code,exc.description)),exc.code
    if isinstance(exc,ValueError):
        return jsonify(error=str(exc)),400
    logging.exception("Request error")
    return jsonify(error="操作未完成，请重试或检查原稿文件。"),500

@app.get("/")
def home():
    return app.send_static_file("index.html")

@app.get("/api/info")
def info():
    return jsonify(product="Slideproof",names=NAMES, routes={a:{b:route(a,b) for b in NAMES if route(a,b)} for a in NAMES},
                   engines={a:{b:engine(a,b) for b in NAMES if route(a,b)} for a in NAMES})

def project(pid,c):
    p=c.execute("SELECT * FROM project WHERE id=?",(pid,)).fetchone()
    if not p:
        abort(404)
    return p

@app.get("/api/projects")
def recent():
    with db() as c:
        return jsonify([dict(x) for x in c.execute("SELECT id,name,source,targets,created FROM project ORDER BY created DESC LIMIT 100")])

@app.post("/api/projects")
def create():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        raise ValueError("请选择演示文稿。")
    name = Path(upload.filename).name[:220]
    suffix = Path(name).suffix.lower()
    if suffix not in (".pptx",".ppt"):
        raise ValueError("支持 .pptx 和普通 PowerPoint 97–2003 .ppt。")
    src, targets = request.form.get("source"), list(dict.fromkeys(request.form.getlist("targets")))
    if src not in NAMES or not targets or any(not route(src,t) for t in targets):
        raise ValueError("请选择本机支持的源语言和至少一个不同的目标语言。")
    terms = [x.strip() for x in request.form.get("terms","").splitlines() if x.strip()]
    if len(terms)>150 or any(len(t)>150 for t in terms):
        raise ValueError("术语最多 150 条，每条不超过 150 字。")
    original = upload.read(64*1024**2+1)
    if len(original) > 64*1024**2:
        raise ValueError("文件超过 64 MB。")
    data = original
    if suffix == ".ppt":
        if not olefile.isOleFile(io.BytesIO(original)):
            raise ValueError("此文件不是标准的旧版 .ppt。")
        with olefile.OleFileIO(io.BytesIO(original)) as old:
            if not old.exists("PowerPoint Document") or any(
                re.search(r"vba|activex|objectpool|encryptedpackage|cryptsession", "/".join(p),re.I) for p in old.listdir()):
                raise ValueError("旧稿含活动内容、加密或不支持的结构，请另存为无宏 PPTX。")
        data = convert(original,ext="ppt",target="pptx")
    try:
        model = read_presentation(data)
    except (BadZipFile,KeyError,AttributeError,TypeError,IndexError,OSError) as exc:
        raise ValueError("无法读取演示文稿结构，请用演示软件重新另存为普通 PPTX。") from exc
    pid = uuid.uuid4().hex
    folder = STORE/pid
    folder.mkdir(mode=0o700)
    try:
        (folder/"source.pptx").write_bytes(data)
        if suffix == ".ppt":
            (folder/"original.ppt").write_bytes(original)
        with db() as c:
            c.execute("INSERT INTO project VALUES(?,?,?,?,?,?,?)",
                      (pid,name,src,json.dumps(targets),json.dumps(terms),json.dumps(model,ensure_ascii=False),time.time()))
            c.executemany("INSERT INTO segment(project,lang,page,id,src,links) VALUES(?,?,?,?,?,?)",
                          ((pid,t,i,p["id"],p["source"],json.dumps(p["links"])) for i,page in enumerate(model["pages"])
                           for t in targets for obj in page["objects"] for p in obj["paragraphs"]))
    except Exception:
        import shutil
        shutil.rmtree(folder)
        raise
    signal.set()
    return jsonify(id=pid),201

def counts(c,pid):
    return [dict(x) for x in c.execute("SELECT lang,state,count(*) AS n FROM segment WHERE project=? GROUP BY lang,state",(pid,))]

@app.get("/api/p/<pid>")
def metadata(pid):
    with db() as c:
        p=project(pid,c)
        return jsonify(id=pid,name=p["name"],source=p["source"],targets=json.loads(p["targets"]),model=json.loads(p["model"]),counts=counts(c,pid))

def page_data(c,pid,lang,page=None):
    condition = " AND page=?" if page is not None else ""
    args = (pid,lang,page) if page is not None else (pid,lang)
    rows = {r["id"]:dict(r) for r in c.execute("SELECT id,text,size,state,error,version FROM segment WHERE project=? AND lang=?"+condition,args)}
    boxes = {r["key"]:json.loads(r["box"]) for r in c.execute("SELECT key,box FROM layout WHERE project=? AND lang=?",(pid,lang))
             if page is None or r["key"].startswith(str(page)+".")}
    return rows, boxes

def check_page(p,lang,n=None):
    model=json.loads(p["model"])
    if (lang!="source" and lang not in json.loads(p["targets"])) or (n is not None and not 0<=n<len(model["pages"])):
        abort(404)
    return model

@app.get("/api/p/<pid>/<lang>/<int:n>")
def page_state(pid,lang,n):
    with db() as c:
        check_page(project(pid,c),lang,n)
        rows,boxes=page_data(c,pid,lang,n)
        failed=c.execute("SELECT page,id FROM segment WHERE project=? AND lang=? AND state='error' ORDER BY page,rowid LIMIT 1",
                         (pid,lang)).fetchone()
        return jsonify(rows=rows,boxes=boxes,counts=counts(c,pid),firstError=dict(failed) if failed else None)

@app.post("/api/p/<pid>/<lang>/edit")
def edit(pid,lang):
    body = request.get_json()
    sid=body.get("id","")
    with db() as c:
        p=project(pid,c)
        row=c.execute("SELECT * FROM segment WHERE project=? AND lang=? AND id=?",(pid,lang,sid)).fetchone()
        if not row:
            abort(404)
        text=body.get("text")
        size=body.get("size")
        if not isinstance(text,str) or len(text)>30000 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]",text):
            raise ValueError("文字过长或包含不支持的控制字符。")
        if size is not None and (not isinstance(size,(float,int)) or not 1<=size<=400):
            raise ValueError("字号范围为 1–400 pt。")
        if not c.execute("""UPDATE segment SET state='reviewed',text=?,size=?,error='',version=version+1
                         WHERE project=? AND lang=? AND id=? AND version=?""",(text,size,pid,lang,sid,body.get("version"))).rowcount:
            abort(409)
        if (box:=body.get("box")) is not None:
            key=sid.rsplit(".",1)[0]
            model=json.loads(p["model"])
            obj=next(o for o in model["pages"][row["page"]]["objects"] if f"{row['page']}.{o['key']}"==key)
            if not obj["movable"] or len(box)!=4 or not all(isinstance(v,(int,float)) and math.isfinite(v) and abs(v)<20000 for v in box) or min(box[2:])<1:
                raise ValueError("文本框尺寸或位置无效。")
            current=c.execute("SELECT box FROM layout WHERE project=? AND lang=? AND key=?",(pid,lang,key)).fetchone()
            baseline=json.loads(current[0]) if current else obj["box"]
            if baseline!=body.get("baseBox"):
                abort(409)
            c.execute("INSERT OR REPLACE INTO layout VALUES(?,?,?,?)",(pid,lang,key,json.dumps(box)))
    return jsonify(saved=True)

@app.post("/api/p/<pid>/<lang>/<int:n>/retry")
def retry(pid,lang,n):
    with db() as c:
        check_page(project(pid,c),lang,n)
        sid=request.get_json().get("id")
        cond=" AND id=?" if sid else ""
        args=(pid,lang,n,sid) if sid else (pid,lang,n)
        rows=c.execute("UPDATE segment SET state='pending',error='',version=version+1 WHERE project=? AND lang=? AND page=? AND state IN ('error','done')"+cond,args).rowcount
    signal.set()
    return jsonify(queued=rows)

@app.get("/api/p/<pid>/original")
def original(pid):
    with db() as c:
        p=project(pid,c)
    name=p["name"]
    path=STORE/pid/("original.ppt" if name.lower().endswith(".ppt") else "source.pptx")
    return send_file(path,as_attachment=True,download_name=name)

@app.get("/api/p/<pid>/<lang>/<int:n>/preview.png")
def preview(pid,lang,n):
    folder=STORE/pid
    lock=preview_locks[hash((pid,lang,n))%len(preview_locks)]
    with lock:
        with db() as c:
            model=check_page(project(pid,c),lang,n)
            rows,boxes=page_data(c,pid,lang,n)
        key=hashlib.sha256(json.dumps(["native-fonts-links-v1",[(s,r["text"],r["size"]) for s,r in rows.items() if r["state"] in ("done","reviewed")],boxes]).encode()).hexdigest()
        cache=folder/f"preview-{n}-{lang}-{key}.png"
        if not cache.exists():
            native=build_native(folder/"source.pptx",model,rows,boxes,lang,only_page=n)
            cache.write_bytes(to_png(convert(native)))
            for old in folder.glob(f"preview-{n}-{lang}-*.png"):
                if old!=cache:
                    old.unlink(missing_ok=True)
        image=cache.read_bytes()
    return send_file(io.BytesIO(image),mimetype="image/png",etag=key)

@app.get("/api/p/<pid>/<lang>/export/<fmt>")
def export(pid,lang,fmt):
    with db() as c:
        p=project(pid,c)
        if lang=="source" or fmt not in ("pptx","pdf"):
            abort(404)
        model=check_page(p,lang)
        rows,boxes=page_data(c,pid,lang)
        if any(r["state"] not in ("reviewed","done") for r in rows.values()):
            raise ValueError("仍有待翻或失败段落。请完成重试或人工审定后导出。")
    native=build_native(STORE/pid/"source.pptx",model,rows,boxes,lang)
    data=convert(native) if fmt=="pdf" else native
    return send_file(io.BytesIO(data),as_attachment=True,download_name=f"{Path(p['name']).stem}-{lang}.{fmt}",
                     mimetype="application/pdf" if fmt=="pdf" else "application/vnd.openxmlformats-officedocument.presentationml.presentation")

if __name__=="__main__":
    import fcntl
    from waitress import serve
    lease=(STORE/"service.lock").open("a")
    fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
    initialize()
    print(f"Slideproof http://127.0.0.1:{PORT}/",flush=True)
    serve(app,host="127.0.0.1",port=PORT,threads=8,max_request_body_size=66*1024**2,channel_timeout=360)

