"""Parse approved course inputs into stable, inspectable evidence anchors."""
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_BYTES = 12 * 1024 * 1024
MAX_POINTS = 1600
ALLOWED = {".md", ".txt", ".docx", ".pdf"}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CHAPTER = re.compile(r"^(?:第[一二三四五六七八九十百零〇\d]+[章节单元]|(?:chapter|unit|section)\s+\d+\b|\d{1,2}[.、]\s*\S)", re.I)


def text_rows(data):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("文件编码无法识别，请另存为 UTF-8。")
    if "\x00" in text:
        raise ValueError("文件含无法识别的二进制文本。")
    in_code = False
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line.startswith(("```", "~~~")):
            in_code = not in_code
            continue
        marker = re.match(r"^(#{1,6})\s+(.+?)(?:\s+#+)?$", line)
        rank = len(marker[1]) if marker and not in_code else 0
        if not rank and not in_code and len(line) <= 75 and CHAPTER.match(line):
            rank = 2
        yield (marker[2] if rank and marker else line), rank, f"第 {number} 行"


def docx_rows(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 12 * 1024 * 1024:
                raise ValueError("Word 正文超出处理上限。")
            root = ET.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise ValueError("Word 文档损坏或格式无法识别。") from exc
    for number, para in enumerate(root.iter(WORD + "p"), 1):
        line = "".join(part.text or "" for part in para.iter(WORD + "t")).strip()
        style = para.find(WORD + "pPr/" + WORD + "pStyle")
        name = style.get(WORD + "val", "") if style is not None else ""
        marker = re.fullmatch(r"(?:heading|标题)\s*(\d+)", name, re.I)
        rank = int(marker[1]) + 1 if marker else (2 if CHAPTER.match(line) and len(line) <= 75 else 0)
        yield line, rank, f"第 {number} 段"


def pdf_rows(data):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("当前环境缺少 PDF 解析依赖，请按 README 安装 requirements.txt。") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("请先解锁 PDF，再导入可读副本。")
        if len(reader.pages) > 200:
            raise ValueError("PDF 最多支持 200 页，请拆分文件。")
        for page, contents in enumerate(reader.pages, 1):
            for number, line in enumerate((contents.extract_text() or "").splitlines(), 1):
                line = line.strip()
                marker = re.match(r"^(#{1,6})\s+(.+)", line)
                rank = len(marker[1]) if marker else (2 if CHAPTER.match(line) and len(line) <= 75 else 0)
                yield (marker[2] if marker else line), rank, f"第 {page} 页 · 第 {number} 行"
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("PDF 文本无法提取，请确认文件可阅读。") from exc


def point_label(text):
    first = re.split(r"[:：。；!?！？]", text, maxsplit=1)[0].strip()
    return first[:24] or "正文"


def parse(filename, data):
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError("请选择 PDF、DOCX、TXT 或 Markdown 文件。")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("文件为空或超出 12 MB。")
    parser = {".pdf": pdf_rows, ".docx": docx_rows}.get(suffix, text_rows)
    title = Path(filename).stem[:100] or "未命名资料"
    chapters = []
    current = None
    pending = None
    point_count = 0
    for line, rank, locator in parser(data):
        if not line:
            continue
        if rank == 1 and not chapters and current is None:
            title = line[:100]
            continue
        if rank in (1, 2):
            current = {"id": f"c{len(chapters) + 1}", "title": line[:100], "locator": locator, "points": []}
            chapters.append(current)
            pending = None
            continue
        if rank >= 3:
            pending = line[:80]
            continue
        if current is None:
            current = {"id": "c1", "title": "正文", "locator": locator, "points": []}
            chapters.append(current)
        if len(line) < 8:
            continue
        for offset in range(0, len(line), 440):
            excerpt = line[offset:offset+440]
            if len(excerpt.strip()) < 8:
                break
            point_count += 1
            if point_count > MAX_POINTS:
                raise ValueError("正文段落过多，请按章节拆分资料。")
            key = f"{current['id']}-p{len(current['points']) + 1}"
            label = pending or point_label(excerpt)
            current["points"].append({"id": key, "label": label, "quote": excerpt, "locator": locator})
            pending = None
    chapters = [chapter for chapter in chapters if chapter["points"]]
    if not chapters:
        raise ValueError("没有可出题的正文。图像型 PDF 请先做文字识别后再上传。")
    return {"title": title, "filename": filename, "chapters": chapters}


def source_points(material, keys):
    entries = {}
    for chapter in material["chapters"]:
        if chapter["id"] in keys:
            for item in chapter["points"]:
                entries[item["id"]] = {**item, "chapter_id": chapter["id"], "chapter_title": chapter["title"]}
    return entries
