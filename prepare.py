"""Rebuild this Mac installation from the source and pinned dependencies."""
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

BASE=Path(__file__).resolve().parent
RUNTIME=BASE/".runtime"
def run(*args):
    subprocess.run([str(a) for a in args],cwd=BASE,check=True)
def download(url,path):
    run("curl","--fail","--location","--show-error","--retry","2","--output",path,url)
def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
def verify_app(app):
    run("codesign","--verify","--deep","--strict","-R=anchor apple generic and certificate leaf[subject.OU] = \"7P5S3ZLCN7\"",app)
    run("spctl","--assess","--type","execute",app)
def main():
    if sys.version_info[:2]!=(3,12) or platform.system()!="Darwin" or platform.machine()!="arm64":
        raise SystemExit("此安装入口用于 Apple Silicon Mac 和 Python 3.12。")
    RUNTIME.mkdir(exist_ok=True)
    env=BASE/".venv"
    if not (env/"bin/python").exists():
        run(sys.executable,"-m","venv",env)
    # uv-created environments may omit pip.
    if not (env/"bin/pip").exists():run(env/"bin/python","-m","ensurepip")
    run(env/"bin/python","-m","pip","install","-r",BASE/"requirements.txt")
    manifest=json.loads((BASE/"model-checksums.json").read_text())
    with tempfile.TemporaryDirectory(prefix="slideproof-setup-") as work:
        tmp=Path(work)
        for direction in ("en_zh","zh_en","en_fr","fr_en"):
            prefix=f"translate-{direction}-1_9/"
            expected={p:h for p,h in manifest.items() if p.startswith(prefix)}
            if all((RUNTIME/p).is_file() and digest(RUNTIME/p)==h for p,h in expected.items()):
                continue
            archive=tmp/(direction+".zip")
            download("https://argos-net.com/v1/"+prefix.rstrip("/")+".argosmodel",archive)
            with ZipFile(archive) as z:
                for name,sha in expected.items():
                    data=z.read(name)
                    if hashlib.sha256(data).hexdigest()!=sha:
                        raise ValueError("模型部件校验失败 "+name)
                    p=RUNTIME/name;p.parent.mkdir(parents=True,exist_ok=True)
                    temp=p.with_suffix(".partial");temp.write_bytes(data);temp.replace(p)
        app=RUNTIME/"LibreOffice.app"
        if not app.is_dir():
            installed=Path("/Applications/LibreOffice.app")
            if installed.is_dir():
                verify_app(installed);run("ditto",installed,app)
            else:
                version="26.8.3"
                url=f"https://download.documentfoundation.org/libreoffice/stable/{version}/mac/aarch64/LibreOffice_{version}_MacOS_aarch64.dmg"
                dmg=tmp/"office.dmg";download(url,dmg)
                if digest(dmg) not in {"66524a2350123ab7dfd48c76be86f3e8e371fb2e2acb606cd0e734e9aa455454",
                                      "de943203795e5057785f65515063e2db5eb60b0bb6d8e2534fec59e5cc5fb988"}:
                    raise ValueError("LibreOffice 下载内容超出已核对的版本，请核验来源。")
                mount=tmp/"volume";mount.mkdir()
                run("hdiutil","attach","-readonly","-nobrowse","-mountpoint",mount,dmg)
                try:
                    verify_app(mount/"LibreOffice.app");run("ditto",mount/"LibreOffice.app",app)
                finally:run("hdiutil","detach",mount)
        verify_app(app)
    run("swiftc","-O","-Xcc","-fmodule-map-file=/Library/Developer/CommandLineTools/usr/include/swift/module.modulemap",
        BASE/"AppleTranslate.swift","-o",RUNTIME/"apple-translate")
    run(RUNTIME/"apple-translate","--pairs")
    print("\n准备完成。运行 启动演示文稿翻译.command。")
if __name__=="__main__":main()

