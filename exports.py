"""Create ordinary OOXML packages and readable Markdown from reviewed question sets."""
import io
import re
import zipfile
from xml.sax.saxutils import escape

from engine import LEVEL_NAMES, TYPE_NAMES

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def xml(value):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", str(value)))


def answer(item):
    value = item["answer"]
    if isinstance(value, list):
        return "；".join(f"{chr(65+i)}. {item['options'][i]}" for i in value)
    return value


def pack(parts, overrides, root, *, png_images=None):
    out = io.BytesIO()
    types = "".join(f'<Override PartName="/{p}" ContentType="application/vnd.openxmlformats-officedocument.{kind}+xml"/>' for p, kind in overrides.items())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        image_type = '<Default Extension="png" ContentType="image/png"/>' if png_images else ""
        archive.writestr("[Content_Types].xml", f'<Types xmlns="{CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{image_type}{types}</Types>')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{OFFICE}officeDocument" Target="{root}"/></Relationships>')
        for name, data in parts.items():
            archive.writestr(name, '<?xml version="1.0" encoding="UTF-8"?>' + data)
        for name, image in (png_images or {}).items():
            archive.writestr(name,image)
    return out.getvalue()


def docx(questions, answers=True):
    lines = [("题研工坊 · 试题集", True)]
    for i, item in enumerate(questions, 1):
        lines.append((f"{i}. [{TYPE_NAMES[item['type']]} · {LEVEL_NAMES[item['difficulty']]}] {item['stem']}", True))
        lines.extend((f"{chr(65+j)}. {value}", False) for j, value in enumerate(item["options"]))
        if answers:
            lines.extend([(f"答案　{answer(item)}", False), (f"解析　{item['explanation']}", False),
                          (f"原文　{item['chapter_title']} · {item['locator']}　{item['quote']}", False)])
        lines.append(("", False))
    return word_document(lines)


def word_document(lines):
    def paragraph(text, bold):
        style = "<w:rPr><w:b/></w:rPr>" if bold else ""
        return f'<w:p><w:r>{style}<w:t xml:space="preserve">{xml(text)}</w:t></w:r></w:p>'
    body = "".join(paragraph(text, bold) for text, bold in lines)
    content = f'<w:document xmlns:w="{W}"><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>'
    return pack({"word/document.xml": content}, {"word/document.xml": "wordprocessingml.document.main"}, "word/document.xml")


def xlsx(questions, answers=True):
    headers = ["序号", "题型", "难度", "章节", "知识点", "题干", "A", "B", "C", "D"]
    if answers:
        headers += ["答案", "解析", "原文", "定位"]
    rows = [headers]
    for i, item in enumerate(questions, 1):
        row = [i, TYPE_NAMES[item["type"]], LEVEL_NAMES[item["difficulty"]], item["chapter_title"], item["knowledge"], item["stem"]]
        row += item["options"] + [""] * (4-len(item["options"]))
        if answers:
            row += [answer(item), item["explanation"], item["quote"], item["locator"]]
        rows.append(row)

    def make_row(i, values):
        cells = "".join(
            f'<c r="{chr(65+j)}{i}" t="inlineStr"><is><t xml:space="preserve">{xml(value)}</t></is></c>'
            for j, value in enumerate(values)
        )
        return f'<row r="{i}">{cells}</row>'
    sheet = "".join(make_row(i, row) for i, row in enumerate(rows, 1))
    parts = {
        "xl/workbook.xml": f'<workbook xmlns="{S}" xmlns:r="{OFFICE.rstrip("/") }"><sheets><sheet name="题库" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{OFFICE}worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{S}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="3" width="12" customWidth="1"/><col min="4" max="5" width="24" customWidth="1"/><col min="6" max="14" width="45" customWidth="1"/></cols><sheetData>{sheet}</sheetData><autoFilter ref="A1:{chr(64+len(headers))}{len(rows)}"/></worksheet>',
    }
    return pack(parts, {"xl/workbook.xml": "spreadsheetml.sheet.main", "xl/worksheets/sheet1.xml": "spreadsheetml.worksheet"}, "xl/workbook.xml")


def markdown(questions, answers=True):
    out = ["# 题研工坊 · 试题集", ""]
    for i, item in enumerate(questions, 1):
        out += [f"## {i}. {TYPE_NAMES[item['type']]} · {LEVEL_NAMES[item['difficulty']]}", "", item["stem"], ""]
        out.extend(f"- {chr(65+j)}. {value}" for j, value in enumerate(item["options"]))
        if answers:
            out += ["", f"**答案**　{answer(item)}", "", f"**解析**　{item['explanation']}", "",
                    f"**出处**　{item['chapter_title']} · {item['locator']}", "", f"> {item['quote']}"]
        out.append("")
    return "\n".join(out).encode("utf-8")


def paper_lines(paper, teacher):
    snapshot = paper["snapshot"]
    blueprint = snapshot["blueprint"]
    edition = "教师版" if teacher else "考生卷"
    lines = [(f"{paper['title']} · {edition}", 1),
             (f"限时 {blueprint['duration']} 分钟　满分 {blueprint['total_points']} 分　V{paper['version']}", 0)]
    if not teacher:
        lines.append(("姓名 ____________________　班级 ____________________", 0))
    ordinal = 0
    for section in snapshot["sections"]:
        lines.extend([("", 0), (f"{section['title']}（{section['count']} 题，每题 {section['points']} 分）", 2)])
        for item in section["items"]:
            ordinal += 1
            lines.append((f"{ordinal}. {item['stem']}", 3))
            lines.extend((f"{chr(65+j)}. {value}", 0) for j, value in enumerate(item["options"]))
            if teacher:
                lines.extend([(f"参考答案　{answer(item)}", 0), (f"解析　{item['explanation']}", 0),
                              (f"知识点　{item['knowledge']} · {LEVEL_NAMES[item['difficulty']]}", 0),
                              (f"教材出处　{item['chapter_title']} · {item['locator']}　{item['quote']}", 0),
                              (f"题库记录　{item['question_id']} · V{item['question_version']}", 0)])
            elif item["type"] == "brief":
                lines.extend([("________________________________________________________________", 0)] * 3)
            lines.append(("", 0))
    return lines


def paper_docx(paper, teacher):
    return word_document([(text, level > 0) for text, level in paper_lines(paper, teacher)])


def paper_markdown(paper, teacher):
    lines = [("#" * level + " " if level else "") + text for text, level in paper_lines(paper, teacher)]
    return ("\n\n".join(lines).rstrip() + "\n").encode("utf-8")
