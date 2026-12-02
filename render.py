import os
import subprocess
import tempfile
from pathlib import Path
from threading import BoundedSemaphore

import pymupdf

BASE = Path(__file__).resolve().parent
OFFICE = BASE / ".runtime/LibreOffice.app/Contents/MacOS/soffice"
slots = BoundedSemaphore(2)

def convert(data, ext="pptx", target="pdf"):
    if not OFFICE.is_file():
        raise ValueError("本机排版引擎尚未安装，无法生成预览或导出 PDF。")
    with slots, tempfile.TemporaryDirectory(prefix="slideproof-") as tmp:
        folder = Path(tmp).resolve()
        src = folder / ("document." + ext)
        src.write_bytes(data)
        profile = folder / "profile"
        user = profile / "user"
        user.mkdir(parents=True)
        (user/"registrymodifications.xcu").write_text(
            '<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" '
            'oor:op="fuse"><value>3</value></prop></item></oor:items>')
        # The rendering process has its own empty profile, temporary HOME and no IP network.
        # Deny reading arbitrary files from the account or mounted company shares.
        esc = lambda p: str(p).replace("\\","\\\\").replace('"','\\"')
        policy = (f'(version 1)(allow default)(deny network-outbound (remote ip "*:*"))'
                  f'(deny file-read-data file-write* (subpath "{esc(Path.home())}") (subpath "/Volumes"))'
                  f'(allow file-read* file-read-data (subpath "{esc(BASE / ".runtime/LibreOffice.app")}")'
                  f' (subpath "{esc(Path.home()/"Library/Fonts")}"))'
                  f'(allow file-read* file-read-data file-write* (subpath "{esc(folder)}"))')
        font_config=folder/"fonts.conf"
        font_config.write_text('<fontconfig><dir>/System/Library/Fonts</dir><dir>/Library/Fonts</dir>'
                               '<dir>/System/Library/AssetsV2/com_apple_MobileAsset_Font8</dir>'
                               '<dir>'+esc(Path.home()/"Library/Fonts")+'</dir>'
                               '<cachedir>'+esc(folder/"font-cache")+'</cachedir></fontconfig>')
        env = {**os.environ, "HOME":str(folder), "TMPDIR":str(folder), "SAL_USE_VCLPLUGIN":"svp",
               "FONTCONFIG_FILE":str(font_config), "SAL_FONTPATH":"/System/Library/Fonts"}
        export_filter = ('pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}'
                         if target=="pdf" else target)
        args = ["/usr/bin/sandbox-exec","-p",policy,str(OFFICE),
                "-env:UserInstallation="+profile.as_uri(),"--headless","--nologo","--norestore",
                "--nodefault","--nofirststartwizard","--convert-to",export_filter,"--outdir",str(folder),str(src)]
        try:
            result = subprocess.run(args, cwd=folder,env=env,capture_output=True,timeout=240)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("排版超过四分钟，请检查原稿中的超大媒体或分卷处理。") from exc
        dest = folder / ("document."+target.split(":")[0])
        if result.returncode or not dest.is_file():
            import logging
            logging.warning("Render failed %s: %s", result.returncode,(result.stderr+result.stdout)[-1800:].decode(errors="replace"))
            raise ValueError("本机排版引擎无法打开此文件，请检查原稿或重新另存为 PPTX。")
        return dest.read_bytes()

def to_png(pdf):
    with pymupdf.open(stream=pdf,filetype="pdf") as doc:
        if not len(doc):
            raise ValueError("当前页没有可预览内容。")
        page = doc[0]
        zoom = min(2.2, 1450/max(page.rect.width,page.rect.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom), alpha=False)
        return pix.tobytes("png")

