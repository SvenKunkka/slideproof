"""Original test material, made locally from geometric illustrations and editable shapes."""
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

OUT=Path(__file__).resolve().parent/"samples"
OUT.mkdir(exist_ok=True)
def rgb(x): return RGBColor.from_string(x)
def label(slide,text,x,y,w,h,size,color="193A4F",bold=False):
    shape=slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame=shape.text_frame
    frame.word_wrap=True
    r=frame.paragraphs[0].add_run()
    r.text=text
    r.font.size=Pt(size)
    r.font.bold=bold
    r.font.color.rgb=rgb(color)
    r.font.name="Arial"
    return shape
def art(kind):
    im=Image.new("RGB",(800,550),"#c1ded7" if kind=="en" else "#c8dbed")
    d=ImageDraw.Draw(im)
    if kind=="en":
        for points,c in [([(0,210),(140,95),(270,210),(420,65),(680,210),(800,122),(800,550),(0,550)],"#608e8c"), ([(0,295),(175,195),(325,270),(500,145),(690,240),(800,185),(800,550),(0,550)],"#345d67")]:
            d.polygon(points,fill=c)
        d.polygon([(0,340),(800,330),(800,550),(0,550)],fill="#69a4a8")
        for y in range(355,520,20):
            d.line([(50+int(y*.22),y),(240+int(y*.4),y)],fill="#a5d0c7",width=3)
    else:
        d.ellipse((470,65,570,165),fill="#fff0ac")
        d.polygon([(0,350),(170,155),(300,290),(470,175),(680,340),(800,215),(800,550),(0,550)],fill="#7189a2")
        d.polygon([(0,410),(210,290),(440,378),(610,245),(800,362),(800,550),(0,550)],fill="#415b72")
        d.polygon([(0,515),(205,385),(375,455),(540,350),(800,480),(800,550),(0,550)],fill="#223d52")
    buf=BytesIO();im.save(buf,format="PNG");buf.seek(0);return buf
def build(src):
    en=src=="en";d=Presentation();w=12 if en else 10;h=6.75 if en else 7.5
    d.slide_width=Inches(w);d.slide_height=Inches(h)
    blank=d.slide_layouts[6]
    pg=d.slides.add_slide(blank)
    pg.background.fill.solid();pg.background.fill.fore_color.rgb=rgb("F0F5F3" if en else "EEF3F8")
    label(pg,"River notebook" if en else "山脊观测手记",.5,.47,w*.64,.95,30,bold=True)
    label(pg,"Volunteers measure water depth every morning." if en else "志愿者在日落前记录山顶风速。",.5,1.65,w*.4,1.65,21)
    label(pg,"Sensor RX-42 records 36 mm of rainfall." if en else "记录仪 TR-17 的探头长 85 mm。",.5,3.7,w*.40,1.15,15)
    s=label(pg,"Field notes" if en else "观测记录",.5,h-.85,w*.40,.52,13)
    s.text_frame.paragraphs[0].runs[0].hyperlink.address="https://example.org/observations"
    pg.shapes.add_picture(art(src), Inches(w*.50), Inches(1.4), Inches(w*.46), Inches(h-2.2))
    two=d.slides.add_slide(blank)
    label(two,"Weekly readings" if en else "本周观测数据",.5,.35,w-.8,.85,28,bold=True)
    content=[["Station","Depth"],["North bank","32 mm"],["Old bridge","48 mm"]] if en else [["站点","费用"],["东坡","¥68.50"],["林间小屋","¥92.00"]]
    tbl=two.shapes.add_table(3,2, Inches(.55), Inches(1.7), Inches(w*.43), Inches(2.2)).table
    for i,row in enumerate(content):
        for j,t in enumerate(row):
            cell=tbl.cell(i,j);cell.text=t
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size=Pt(16);run.font.name="Arial"
    series=CategoryChartData();series.categories=["N","S","W"];series.add_series("Level" if en else "读数",(32,24,48))
    two.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(w*.52), Inches(1.45), Inches(w*.43), Inches(2.8), series)
    s=label(two,"Use " if en else "使用 ",.5,h-1.4,w-.9,.9,16)
    p=s.text_frame.paragraphs[0];r=p.add_run();r.text="AuroraLab";r.font.bold=True;r.font.size=Pt(16)
    r=p.add_run();r.text=" to verify the measurements." if en else " 核验现场读数。";r.font.size=Pt(16)
    d.save(OUT/("River notebook.pptx" if en else "山脊观测手记.pptx"))
if __name__=="__main__":
    build("en");build("zh")

