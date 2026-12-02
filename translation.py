"""Local Argos 1.9 translation models, invoked directly through CTranslate2."""
import re
import json
import subprocess
from functools import lru_cache
from pathlib import Path

import ctranslate2
import sentencepiece

BASE = Path(__file__).resolve().parent
NAMES = {"zh": "简体中文", "en": "English", "fr": "Français"}
PAIRS = (("en", "zh"), ("zh", "en"), ("en", "fr"), ("fr", "en"))
APPLE = BASE / ".runtime/apple-translate"
try:
    NATIVE = {tuple(e) for e in json.loads(subprocess.check_output([APPLE,"--pairs"],timeout=15))}
except (OSError, ValueError, subprocess.SubprocessError):
    NATIVE = set()
if any("ja" in pair for pair in NATIVE):
    NAMES["ja"] = "日本語"
LITERALS = (
    r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+(?<![.,;!?])"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|(?<![A-Za-z0-9])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*"
    r"|(?:[$€£¥￥]\s*)?[+-]?\d+(?:[.,]\d+)*(?:\s*[–~±×]\s*\d+(?:[.,]\d+)*)?(?:[ \u00a0]?(?:mAh|kWh|MHz|GHz|kHz|Hz|mm|cm|km|kg|mg|ml|mL|ms|°C|°F|m²|m³|GB|MB|W|V|g|m|%)(?![A-Za-z]))?"
)

def model_path(a, b):
    return BASE / ".runtime" / f"translate-{a}_{b}-1_9"

def route(a, b):
    direct = (a, b)
    edges = [direct] if direct in PAIRS or direct in NATIVE else [(a, "en"), ("en", b)]
    if a == b or any(e not in NATIVE and (e not in PAIRS or not (model_path(*e) / "model/model.bin").is_file()) for e in edges):
        return []
    return edges

def engine(a,b):
    names = dict.fromkeys("Apple 本机翻译" if e in NATIVE else "OPUS-MT" for e in route(a,b))
    return " / ".join(names) + ("（经英语）" if len(route(a,b))>1 else "")

@lru_cache(maxsize=4)
def load(a, b):
    folder = model_path(a, b)
    return (sentencepiece.SentencePieceProcessor(model_file=str(folder / "sentencepiece.model")),
            ctranslate2.Translator(str(folder / "model"), device="cpu", compute_type="int8", intra_threads=3))

def run_model(text, a, b):
    if (a,b) in NATIVE:
        raw = subprocess.run([APPLE],input=json.dumps(dict(source=a,target=b,text=text)).encode(),
                             capture_output=True,timeout=75)
        if raw.returncode:
            raise ValueError("Apple 本机翻译失败，请检查系统已下载的语言或稍后重试。")
        value = json.loads(raw.stdout)["text"].strip()
        if not value:
            raise ValueError("Apple 本机翻译未返回文字。")
        return value
    tokenizer, translator = load(a, b)
    tokens = tokenizer.encode(text, out_type=str)
    if len(tokens) > 380:
        # Avoid the model's truncation limit and preserve natural sentence boundaries.
        pieces = re.split(r"(?<=[。！？.!?])\s*|\n+", text)
        chunks = [p for p in pieces if p.strip()]
        if len(chunks) <= 1:
            raise ValueError("段落超过模型长度；请分段审校或手动录入译文。")
        return (" " if b != "zh" else "").join(run_model(s, a, b) for s in chunks)
    result = translator.translate_batch([tokens], beam_size=4, max_decoding_length=480)[0]
    output = tokenizer.decode_pieces(result.hypotheses[0]).replace("▁", " ").strip()
    if not output or len(result.hypotheses[0]) >= 480:
        raise ValueError("模型没有生成完整译文，请重试或人工填写。")
    return output

def translate(text, src, dst, terms=()):
    value = translate_paragraph(text, src, dst, terms)
    return re.sub(r"(?<=\d)[ \t]+(?=(?:mAh|kWh|MHz|GHz|kHz|Hz|mm|cm|km|kg|mg|ml|mL|ms|°C|°F|GB|MB|W|V|g|m|%)(?![A-Za-z]))", "\u00a0", value)

def translate_paragraph(text, src, dst, terms=()):
    edges = route(src, dst)
    if not edges:
        raise ValueError("本机没有所需语言模型。")
    terms = sorted({s for s in terms if s}, key=len, reverse=True)
    pattern = re.compile("|".join([re.escape(s) for s in terms] + [LITERALS]))
    protected = list(pattern.finditer(text))
    plain = pattern.sub("", text)
    if not any(c.isalpha() for c in plain):
        return text
    def infer(s):
        for a, b in edges:
            s = run_model(s, a, b)
        return s
    output = infer(text)
    if all(output.count(m[0]) >= text.count(m[0]) for m in protected):
        return output
    # Re-run a complete paragraph with protected slots before using anchored spans.
    marked, literals, at = [], [], 0
    for i, m in enumerate(protected):
        marked.extend([text[at:m.start()], f" ZXQ{i}XZ "])
        literals.append(m[0])
        at = m.end()
    result = infer("".join(marked) + text[at:])
    if all(result.count(f"ZXQ{i}XZ") == 1 for i in range(len(literals))):
        for i, literal in enumerate(literals):
            result = result.replace(f"ZXQ{i}XZ", literal)
        return result
    parts, at = [], 0
    for m in protected:
        frag = text[at:m.start()].strip()
        if frag:
            parts.append(infer(frag) if any(c.isalpha() for c in frag) else frag)
        parts.append(m[0])
        at = m.end()
    frag = text[at:].strip()
    if frag:
        parts.append(infer(frag) if any(c.isalpha() for c in frag) else frag)
    return ("" if dst == "zh" else " ").join(parts)

