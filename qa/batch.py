"""Exercise incremental progress and native export for a larger, generated deck."""
import json,time
from io import BytesIO
from playwright.sync_api import sync_playwright,expect
from pptx import Presentation
from pptx.util import Inches,Pt
import pymupdf
from acceptance import URL,OUT
doc=Presentation()
for i in range(64):
    page=doc.slides.add_slide(doc.slide_layouts[6])
    if i==27:page._element.set("show","0")
    box=page.shapes.add_textbox(Inches(.6), Inches(1.1), Inches(8.5), Inches(2))
    run=box.text_frame.paragraphs[0].add_run()
    run.text=f"At station {i+1}, volunteers inspect the river after sunrise."
    run.font.size=Pt(24)
file=BytesIO();doc.save(file)
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome",headless=True);p=browser.new_page()
    p.goto(URL);p.locator("#source").select_option("en")
    p.locator("#file").set_input_files(dict(name="沿河采样巡查-64.pptx",mimeType="application/octet-stream",buffer=file.getvalue()))
    expect(p.locator("#projectName")).to_have_text("沿河采样巡查-64.pptx")
    seen=[];start=time.monotonic()
    while time.monotonic()-start<180:
        value=p.locator("#progress").inner_text()
        if value and (not seen or value!=seen[-1]):seen.append(value)
        if "64 / 64" in value:break
        p.wait_for_timeout(350)
    assert "64 / 64" in seen[-1] and len(seen)>2,seen
    # One page is hidden for presentation, but every original page must be in the exported PDF.
    with p.expect_download(timeout=120000) as handle:p.locator("#pdf").click()
    with pymupdf.open(handle.value.path()) as pdf:
        assert len(pdf)==64,len(pdf)
        assert all(str(i+1) in pdf[i].get_text() or pdf[i].get_text().strip() for i in range(64))
    result={"pages":64,"hiddenPages":1,"exportedPdfPages":64,"progressSamples":seen,"elapsedToExportSeconds":round(time.monotonic()-start,1)}
    (OUT/"batch.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    browser.close()

