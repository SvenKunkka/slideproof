"""Exercise the browser workflow with a separate datastore and a headless Chrome process."""
import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pymupdf
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation

HERE=Path(__file__).resolve().parent
OUT=HERE/"evidence"
OUT.mkdir(exist_ok=True)
URL="http://127.0.0.1:18473/"
def native(path):
    return Presentation(BytesIO(path.read_bytes()))
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def ready_preview(p):
    expect(p.locator("#previewStatus")).to_contain_text(re.compile("原生排版预览|预览失败"),timeout=120000)
    assert p.locator("#previewStatus").inner_text()=="原生排版预览",p.locator("#alert").inner_text()
    p.locator("#raster").evaluate("img=>img.decode()")
def download(p,kind,name):
    with p.expect_download(timeout=120000) as box:p.locator("#"+kind).click()
    obj=box.value;dest=OUT/(name+"."+kind);obj.save_as(dest);return dest
def run(p,src,target,languages,sample,tag,review):
    original=HERE/"samples"/sample
    p.goto(URL);p.locator("#source").select_option(src)
    for l in languages:p.locator(f"#targets input[value='{l}']").check()
    for item in p.locator("#targets input").all():
        if item.get_attribute("value") not in languages:item.uncheck()
    p.locator("#terms").evaluate("(el)=>el.closest('details').open=true");p.locator("#terms").fill("AuroraLab")
    p.locator("#file").set_input_files(original)
    expect(p.locator("#projectName")).to_have_text(sample,timeout=120000)
    project_url=p.url
    p.locator(f"#tabs [data-lang='{target}']").click()
    expect(p.locator("#pptx")).to_be_enabled(timeout=240000);ready_preview(p)
    automatic=p.locator("#translated").input_value()
    assert automatic.strip() and automatic!=p.locator("#originalText").inner_text(),automatic
    all_targets={}
    for k in languages:
        p.locator(f"#tabs [data-lang='{k}']").click();expect(p.locator("#pptx")).to_be_enabled(timeout=240000);ready_preview(p)
        all_targets[k]=p.locator("#translated").input_value()
    p.locator("#tabs [data-lang=source]").click();ready_preview(p);p.screenshot(path=OUT/(tag+"-原文.png"))
    with p.expect_download() as got:p.locator("#original").click()
    raw=OUT/(tag+"-original.pptx");got.value.save_as(raw);assert sha(raw)==sha(original);raw.unlink()
    p.locator(f"#tabs [data-lang='{target}']").click();ready_preview(p)
    x=float(p.locator("#x").input_value())+6;w=float(p.locator("#w").input_value())-18
    p.locator("#translated").fill(review);p.locator("#fontSize").fill("22");p.locator("#x").fill(str(x));p.locator("#w").fill(str(w));p.locator("#h").fill("82")
    p.locator("#save").click();expect(p.locator("#segmentStatus")).to_have_text("已人工审定");ready_preview(p)
    p.locator("#retryPage").click();expect(p.locator("#pptx")).to_be_enabled(timeout=120000)
    p.reload();p.locator(f"#tabs [data-lang='{target}']").click();expect(p.locator("#translated")).to_have_value(review);ready_preview(p)
    p.screenshot(path=OUT/(tag+"-审校.png"))
    p.locator("#pageSelect").select_option("1");ready_preview(p)
    choices=p.locator("#paragraph option").evaluate_all("(a)=>a.map(o=>({v:o.value,t:o.textContent}))")
    cell=next(v["v"] for v in choices if "表格 1 行 1 列" in v["t"])
    p.locator("#paragraph").select_option(cell)
    cell_review="测站编号" if target=="zh" else "Site code"
    p.locator("#translated").fill(cell_review);p.locator("#save").click();expect(p.locator("#segmentStatus")).to_have_text("已人工审定");ready_preview(p)
    p.screenshot(path=OUT/(tag+"-表格.png"))
    # Export target may differ from the visible language.
    p.locator("#tabs [data-lang=source]").click();ready_preview(p);p.locator("#exportLang").select_option(target)
    pptx=download(p,"pptx",tag+"-"+target);pdf=download(p,"pdf",tag+"-"+target)
    src_doc=native(original);out=native(pptx)
    assert len(out.slides)==len(src_doc.slides)==2
    assert (out.slide_width,out.slide_height)==(src_doc.slide_width,src_doc.slide_height)
    title=out.slides[0].shapes[0];assert title.text.replace("\v","\n")==review
    assert round(title.left.pt,2)==round(x,2) and round(title.width.pt,2)==round(w,2)
    assert title.text_frame.paragraphs[0].runs[0].font.size.pt==22
    assert any(s.has_table and s.table.cell(0,0).text==cell_review for s in out.slides[1].shapes)
    assert any(s.has_chart for s in out.slides[1].shapes)
    with ZipFile(original) as a, ZipFile(pptx) as b:
        assert set(a.namelist())==set(b.namelist())
        changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
        assert set(changed)=={"ppt/slides/slide1.xml","ppt/slides/slide2.xml"},changed
        assert b.testzip() is None
    result={"file":sample,"pages":2,"source":src,"autoTitles":all_targets,"reviewedTitle":review,"reviewedCell":cell_review,
           "originalHash":sha(original),"changedParts":changed,"pagePt":[out.slide_width.pt,out.slide_height.pt],"x":x,"width":w}
    with pymupdf.open(pdf) as rendered:
        assert len(rendered)==2
        for i,pg in enumerate(rendered):
            assert abs(pg.rect.width-out.slide_width.pt)<1 and abs(pg.rect.height-out.slide_height.pt)<1
            text=pg.get_text();clean=lambda v:re.sub(r"\s+","",v)
            needle=review if i==0 else cell_review
            assert clean(needle) in clean(text),(needle,text)
            pg.get_pixmap(matrix=pymupdf.Matrix(1.2,1.2)).save(OUT/(tag+f"-PDF-{i+1}.png"))
        result["pdfText"]=[pg.get_text().strip() for pg in rendered]
    for k in languages:
        if k==target:continue
        p.locator("#exportLang").select_option(k);other=download(p,"pptx",tag+"-"+k)
        assert native(other).slides[0].shapes[0].text==all_targets[k]
    p.set_viewport_size({"width":390,"height":844});p.locator(f"#tabs [data-lang='{target}']").click();ready_preview(p)
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.screenshot(path=OUT/(tag+"-窄屏.png"),full_page=True)
    p.set_viewport_size({"width":1440,"height":960})
    return result
def main():
    records=[];errors=[];external=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True);version=browser.version
        page=browser.new_page(viewport={"width":1440,"height":960},accept_downloads=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:external.append(r.url) if r.url.startswith(("http:","https:")) and not r.url.startswith(URL) else None)
        page.goto(URL);expect(page.locator("#source option").first).to_be_attached();page.screenshot(path=OUT/"首页-桌面.png")
        page.set_viewport_size({"width":390,"height":844});page.screenshot(path=OUT/"首页-窄屏.png",full_page=True);page.set_viewport_size({"width":1440,"height":960})
        records.append(run(page,"en","zh",["zh","fr","ja"],"River notebook.pptx","河流","河岸巡测\n晨间记录"))
        records.append(run(page,"zh","en",["en"],"山脊观测手记.pptx","山脊","Ridge watch\nEvening notes"))
        page.goto(URL);page.locator("#file").set_input_files({"name":"broken.pptx","mimeType":"application/octet-stream","buffer":b"Plain text."});expect(page.locator("#alert")).to_contain_text("解压")
        page.locator("#source").select_option("en");page.locator("#file").set_input_files(HERE/"samples/Legacy observation.ppt")
        expect(page.locator("#projectName")).to_have_text("Legacy observation.ppt",timeout=120000);ready_preview(page)
        legacy=page.locator("#projectName").inner_text();native_title=page.locator("#originalText").inner_text()
        assert not errors and not external,(errors,external)
        (OUT/"results.json").write_text(json.dumps(dict(browser=version,checked=records,legacy=[legacy,native_title],pageErrors=errors,externalWebRequests=external),ensure_ascii=False,indent=2))
        browser.close()
if __name__=="__main__":main()

