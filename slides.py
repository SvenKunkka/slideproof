"""Read slide structure; replace only requested native DrawingML parts on export."""
import io
import re
from collections import Counter
from copy import deepcopy
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
def q(key):
    pre, name = key.split(":")
    return f"{{{NS[pre]}}}{name}"

def parse(data):
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("文件含不支持的 XML 文档类型。")
    return ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))

def checked_package(data):
    if len(data) > 64 * 1024**2:
        raise ValueError("单份文件上限为 64 MB。")
    try:
        with ZipFile(io.BytesIO(data)) as z:
            entries = z.infolist()
            if len(entries) > 8000 or sum(x.file_size for x in entries) > 256 * 1024**2:
                raise ValueError("解压后超过 256 MB 或包内文件过多。")
            seen = set()
            for entry in entries:
                name = entry.filename
                path = PurePosixPath(name)
                if name in seen or path.is_absolute() or ".." in path.parts or "\\" in name or entry.flag_bits & 1:
                    raise ValueError("不支持加密、重复部件或不规范的文件路径。")
                seen.add(name)
                if entry.file_size > 80 * 1024**2 or (entry.file_size > 1024**2 and entry.file_size > 500 * max(1, entry.compress_size)):
                    raise ValueError("包内单项过大或压缩比例异常。")
                if re.search(r"vbaproject|activex/|\.vba$", name, re.I):
                    raise ValueError("文件含宏或 ActiveX，请另存为普通 PPTX。")
                if name.endswith((".xml", ".rels")):
                    root = parse(z.read(entry))
                    if name == "[Content_Types].xml" and any("macroenabled" in x.get("ContentType", "").lower() for x in root):
                        raise ValueError("请上传未启用宏的 .pptx 文件。")
                    if name.endswith(".rels"):
                        for rel in root:
                            target = rel.get("Target", "")
                            if rel.get("TargetMode") == "External":
                                if not rel.get("Type", "").endswith("/hyperlink") or not re.match(r"^(https?:|mailto:|#)", target, re.I):
                                    raise ValueError("含外部链接资源；请在演示软件中嵌入资源后重新上传。")
                            elif re.match(r"^[a-zA-Z][\w+.-]*:|^//|\\", target):
                                raise ValueError("不支持外部资源路径。")
            if not {"ppt/presentation.xml", "[Content_Types].xml"}.issubset(seen):
                raise ValueError("文件不是普通 PowerPoint 演示文稿。")
            if z.testzip():
                raise ValueError("压缩包校验失败。")
    except BadZipFile as exc:
        raise ValueError("无法解压，请检查文件是否损坏或受密码保护。") from exc

def point(length):
    return round(int(length) / 12700, 3)

def read_presentation(data):
    checked_package(data)
    doc = Presentation(io.BytesIO(data))
    counts = Counter()
    pages = []
    if not 1 <= len(doc.slides) <= 800:
        raise ValueError("首版支持 1–800 页。")
    for page_index, slide in enumerate(doc.slides):
        objects = []
        def add_body(frame, box, key, label, shape_index, cell=None, movable=False):
            paragraphs = []
            for index, para in enumerate(frame.paragraphs):
                if para._p.find("a:fld", NS) is not None:
                    counts["动态字段段落"] += 1
                    continue
                source = para.text.replace("\v", "\n")
                if not source.strip():
                    continue
                runs = list(para.runs)
                direct = next((r.font.size for r in runs if r.font.size), None)
                font = direct or para.font.size
                links = [r.text for r in runs if r._r.find(".//a:hlinkClick", NS) is not None and r.text and r.text != source]
                paragraphs.append({"id":f"{page_index}.{key}.{index}", "index":index, "source":source,
                                   "size":point(font) if font else 18, "links":links})
                if len(runs) > 1 and len({ET.tostring(r._r.rPr) if r._r.rPr is not None else b"" for r in runs}) > 1:
                    counts["混合字形段落"] += 1
            if paragraphs:
                objects.append(dict(key=key, label=label, box=box, shape=shape_index, cell=cell,
                                    movable=movable, paragraphs=paragraphs))
        for shape_index, shape in enumerate(slide.shapes):
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                counts["组合对象"] += 1
                continue
            if shape.has_chart:
                counts["图表"] += 1
                continue
            if shape.shape_type in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.LINKED_PICTURE):
                counts["图片"] += 1
                continue
            if not shape.has_text_frame and not shape.has_table:
                counts["其他对象"] += 1
                continue
            try:
                box = [point(a) for a in (shape.left, shape.top, shape.width, shape.height)]
            except (TypeError, AttributeError, KeyError, ValueError):
                counts["无法定位的对象"] += 1
                continue
            if shape.has_table:
                table = shape.table
                widths = [point(c.width) for c in table.columns]
                heights = [point(r.height) for r in table.rows]
                for r, row in enumerate(table.rows):
                    for c, cell in enumerate(row.cells):
                        if cell.is_spanned:
                            continue
                        pos = [box[0]+sum(widths[:c]), box[1]+sum(heights[:r]),
                               sum(widths[c:c+cell.span_width]), sum(heights[r:r+cell.span_height])]
                        add_body(cell.text_frame, pos, f"{shape_index}t{r}c{c}", f"表格 {r+1} 行 {c+1} 列",
                                 shape_index, [r,c])
                counts["可编辑表格"] += 1
            else:
                add_body(shape.text_frame, box, str(shape_index), shape.name or "文本框", shape_index, movable=True)
        pages.append(dict(part=str(slide.part.partname).lstrip("/"), objects=objects))
    segments = sum(len(o["paragraphs"]) for pg in pages for o in pg["objects"])
    if segments > 40000:
        raise ValueError("可译段落超过 40,000 个，请分卷导入。")
    return dict(width=point(doc.slide_width), height=point(doc.slide_height), pages=pages,
                coverage=dict(counts), segments=segments)

def styles_and_text(p):
    return [(r.find("a:rPr", NS), r.findtext("a:t", "", NS)) for r in p.findall("a:r", NS)]

def distribute(text, runs):
    """Map existing rich styles to translated words, anchoring retained hyperlinks."""
    if len(runs) <= 1:
        return [text]
    for i, (style, old) in enumerate(runs):
        if style is None or not old.strip():
            continue
        anchored = style.find("a:hlinkClick", NS) is not None or (
            len(old.strip()) >= 3 and any(style.get(k) for k in ("b","i","u")))
        if not anchored:
            continue
        offset = text.find(old)
        if offset < 0 or (i == 0 and offset) or (i == len(runs)-1 and offset+len(old) != len(text)):
            continue
        left = distribute(text[:offset], runs[:i]) if i else []
        right = distribute(text[offset+len(old):], runs[i+1:]) if i+1 < len(runs) else []
        return [*left, old, *right]
    total = sum(len(x[1]) for x in runs) or 1
    breaks = [m.end() for m in re.finditer(r"\s+|(?<=[\u3000-\u9fff])", text)] + [0,len(text)]
    pieces, prev, weight = [], 0, 0
    for _, old in runs[:-1]:
        weight += len(old)
        at = min((x for x in breaks if x >= prev), key=lambda x:abs(x-len(text)*weight/total))
        pieces.append(text[prev:at])
        prev = at
    return pieces + [text[prev:]]

def patch_paragraph(p, text, size, lang):
    runs = styles_and_text(p) or [(None,"")]
    pieces = distribute(text, runs)
    for child in list(p):
        if child.tag in (q("a:r"),q("a:br")):
            p.remove(child)
    index = next((i for i,c in enumerate(p) if c.tag == q("a:endParaRPr")), len(p))
    for (style, _), piece in zip(runs, pieces):
        for n, line in enumerate(piece.split("\n")):
            if n:
                p.insert(index, ET.Element(q("a:br")))
                index += 1
            if not line:
                continue
            run = ET.Element(q("a:r"))
            props = deepcopy(style) if style is not None else ET.Element(q("a:rPr"))
            props.set("lang", {"zh":"zh-CN","en":"en-US","fr":"fr-FR","ja":"ja-JP"}[lang])
            if size is not None:
                props.set("sz", str(round(size*100)))
            run.append(props)
            ET.SubElement(run,q("a:t")).text = line
            p.insert(index,run)
            index += 1

def patch_box(shape, box):
    sp = shape.find("p:spPr", NS)
    xf = sp.find("a:xfrm", NS)
    if xf is None:
        xf = ET.Element(q("a:xfrm"))
        sp.insert(0,xf)
    for tag, attrs, values in (("off",("x","y"),box[:2]),("ext",("cx","cy"),box[2:])):
        child = xf.find("a:"+tag,NS)
        if child is None:
            child = ET.SubElement(xf,q("a:"+tag))
        child.attrib.update({k:str(round(v*12700)) for k,v in zip(attrs,values)})

def xml_bytes(elem):
    return ET.tostring(elem, encoding="UTF-8", xml_declaration=True, standalone=True)

def build_native(source, model, records, boxes, lang, only_page=None):
    buffer = io.BytesIO()
    with ZipFile(source) as original, ZipFile(buffer, "w", ZIP_DEFLATED) as out:
        changes = {}
        for page_index,page in enumerate(model["pages"]):
            if lang == "source" or (only_page is not None and page_index != only_page):
                continue
            root = parse(original.read(page["part"]))
            tree = root.find("p:cSld/p:spTree", NS)
            shapes = [s for s in tree if s.tag in {q("p:"+n) for n in ("sp","grpSp","pic","graphicFrame","cxnSp","contentPart")}]
            for obj in page["objects"]:
                shape = shapes[obj["shape"]]
                if (obj_key := f"{page_index}.{obj['key']}") in boxes and obj["movable"]:
                    patch_box(shape, boxes[obj_key])
                if obj["cell"] is None:
                    body = shape.find("p:txBody", NS)
                else:
                    r,c = obj["cell"]
                    table = shape.find(".//a:tbl", NS)
                    body = table.findall("a:tr",NS)[r].findall("a:tc",NS)[c].find("a:txBody", NS)
                paragraphs = body.findall("a:p", NS)
                for entry in obj["paragraphs"]:
                    row = records.get(entry["id"])
                    if row and row["state"] in ("done","reviewed"):
                        patch_paragraph(paragraphs[entry["index"]],row["text"],row.get("size"),lang)
            changes[page["part"]] = xml_bytes(root)
        if only_page is not None:
            pres = parse(original.read("ppt/presentation.xml"))
            ids = pres.find("p:sldIdLst",NS)
            for i, sid in enumerate(list(ids)):
                if i != only_page:
                    ids.remove(sid)
            changes["ppt/presentation.xml"] = xml_bytes(pres)
        for entry in original.infolist():
            data = changes.get(entry.filename)
            if data is None:
                data = original.read(entry)
            out.writestr(entry,data)
    return buffer.getvalue()

