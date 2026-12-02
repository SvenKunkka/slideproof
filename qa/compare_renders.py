"""Compare native browser-preview images with the downloaded final PDFs."""
from io import BytesIO
import json
import sqlite3
from urllib.request import urlopen
import numpy as np
from PIL import Image
import pymupdf
from acceptance import OUT,HERE,URL
conn=sqlite3.connect(HERE/".work-release/projects.sqlite")
result=[]
for name,lang,stem in [("River notebook.pptx","zh","河流"),("山脊观测手记.pptx","en","山脊")]:
    pid=conn.execute("select id from project where name=? order by created desc limit 1",(name,)).fetchone()[0]
    with pymupdf.open(OUT/(stem+"-"+lang+".pdf")) as pdf:
        for i,pg in enumerate(pdf):
            with urlopen(URL+f"api/p/{pid}/{lang}/{i}/preview.png",timeout=120) as req:
                a=np.array(Image.open(BytesIO(req.read())).convert("RGB"),dtype=np.int16)
            zoom=min(2.2,1450/max(pg.rect.width,pg.rect.height))
            pix=pg.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),alpha=False)
            b=np.array(Image.open(BytesIO(pix.tobytes("png"))).convert("RGB"),dtype=np.int16)
            assert a.shape==b.shape
            diff=float(np.abs(a-b).mean())
            assert diff<1,(name,i,diff)
            if i==0:
                # Actual ink in the edited title region, independent of the PDF text layer.
                x,y,w,h=[42,33.84,280,82]
                crop=b[int(y*zoom):int((y+h)*zoom),int(x*zoom):int((x+w)*zoom)]
                assert int((np.max(crop,axis=2)<160).sum())>300
                assert any(link.get("uri")=="https://example.org/observations" for link in pg.get_links())
            result.append(dict(sample=name,page=i+1,imageSize=list(a.shape[:2][::-1]),meanAbsoluteRGB=round(diff,4)))
(OUT/"render-comparison.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))

