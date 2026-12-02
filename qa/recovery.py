"""Browser regression for a real, recoverable offline translation failure and overflow."""
import json
from io import BytesIO
from acceptance import OUT, URL, ready_preview
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.util import Inches,Pt

deck=Presentation()
pg=deck.slides.add_slide(deck.slide_layouts[6])
shape=pg.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
para=shape.text_frame.paragraphs[0]
run=para.add_run()
run.text=" ".join(["observation"]*560)
run.font.size=Pt(18)
out=BytesIO();deck.save(out)
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome",headless=True)
    p=browser.new_page(viewport={"width":1360,"height":850})
    p.goto(URL);p.locator("#source").select_option("en")
    for cb in p.locator("#targets input").all():
        if cb.get_attribute("value")=="fr":cb.check()
        else:cb.uncheck()
    p.locator("#file").set_input_files({"name":"长段落恢复验证.pptx","mimeType":"application/octet-stream","buffer":out.getvalue()})
    status=p.locator("#segmentStatus")
    expect(status).to_contain_text("超过模型长度",timeout=60000)
    expect(p.locator("#pptx")).to_be_disabled()
    p.locator("#retryOne").click();expect(status).to_contain_text("超过模型长度",timeout=60000)
    ready_preview(p);p.screenshot(path=OUT/"失败段落重试.png")
    p.locator("#translated").fill("Relevé vérifié");p.locator("#w").fill("12")
    expect(p.locator(".hot.over")).to_have_count(1)
    p.locator("#w").fill("280");p.locator("#save").click()
    expect(status).to_have_text("已人工审定");expect(p.locator("#pptx")).to_be_enabled()
    p.locator("#retryPage").click();p.reload()
    expect(p.locator("#translated")).to_have_value("Relevé vérifié");expect(p.locator("#retryOne")).to_be_disabled()
    result={"realModelFailure":"OPUS-MT token limit","retryVisible":True,"exportBlockedDuringFailure":True,
            "manualRecovery":"Relevé vérifié","narrowBoxFlagged":True,"reviewRetainedAfterRetryReload":True}
    (OUT/"recovery.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    browser.close()

