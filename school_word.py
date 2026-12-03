"""Printable A4 school papers with native Word text, tables and response areas."""
from unicodedata import east_asian_width

from exports import OFFICE, REL, W, pack, xml
from school_diagrams import geometry_png, picture_xml


def paragraph(text="", style="Normal", keep=False):
    lines = str(text).splitlines() or [""]
    content = "<w:br/>".join(f'<w:t xml:space="preserve">{xml(line)}</w:t>' for line in lines)
    return (f'<w:p><w:pPr><w:pStyle w:val="{style}"/>'
            + ('<w:keepNext/>' if keep else '')
            + f'</w:pPr><w:r>{content}</w:r></w:p>')


def styles(teacher):
    def style(key, name, size=23, bold=False, color="22262D", spacing=60, centered=False, keep=False):
        leading = 242 if teacher else 280
        if teacher and key != "Title":
            size = min(size, 22) if key not in ("Section","Meta") else size
            spacing = round(spacing * .65)
        props = "".join(('<w:keepNext/>' if keep else '', '<w:keepLines/>',
                         f'<w:spacing w:before="0" w:after="{spacing}" w:line="{leading}" w:lineRule="auto"/>',
                         '<w:jc w:val="center"/>' if centered else ''))
        run = ('<w:rFonts w:ascii="Cambria" w:hAnsi="Cambria" w:eastAsia="宋体"/>'
               + ('<w:b/><w:bCs/>' if bold else '')
               + f'<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
        default = ' w:default="1"' if key == "Normal" else ''
        return (f'<w:style w:type="paragraph" w:styleId="{key}"{default}>'
                f'<w:name w:val="{name}"/><w:pPr>{props}</w:pPr><w:rPr>{run}</w:rPr></w:style>')
    declarations = [
        style("Normal","Normal"),style("Title","Title",36,True,"111111",95,True,True),
        style("Meta","卷面信息",21,False,"3E4D61",110,True,True),
        style("Section","题组标题",27,True,"1D314A",65,keep=True),
        style("Instruction","作答说明",21,False,"39465A",80,keep=True),
        style("Q","题干",23,True,"212529",50),
        style("Option","备选项",22,False,"252A30",28),
        style("Key","评分依据",22,False,"3F4164",70),
        style("Cell","表格正文",21,False,"1D2632",0),
        style("CellHead","表头",21,True,"1D2632",0),
    ]
    return f'<w:styles xmlns:w="{W}">{"".join(declarations)}</w:styles>'


def table(headers, rows):
    columns = len(headers)
    width = 9800 // columns
    properties = ('<w:tblPr><w:tblW w:w="9800" w:type="dxa"/><w:tblBorders>'
                  + "".join(f'<w:{side} w:val="single" w:sz="5" w:color="C2CAD3"/>'
                            for side in ("top","left","bottom","right","insideH","insideV"))
                  + '</w:tblBorders><w:tblCellMar>'
                  + "".join(f'<w:{side} w:w="80" w:type="dxa"/>' for side in ("top","left","bottom","right"))
                  + '</w:tblCellMar></w:tblPr>')
    grid = "<w:tblGrid>" + f'<w:gridCol w:w="{width}"/>' * columns + "</w:tblGrid>"
    result = ["<w:tbl>",properties,grid]
    for i,row in enumerate([headers,*rows]):
        result.append("<w:tr><w:trPr><w:cantSplit/>"+('<w:tblHeader/>' if i == 0 else '')+"</w:trPr>")
        for value in row:
            shade = '<w:shd w:val="clear" w:fill="E8EDF2"/>' if i == 0 else ''
            result.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}'
                          '<w:vAlign w:val="center"/></w:tcPr>'
                          +paragraph(value,"CellHead" if i == 0 else "Cell",keep=i==len(rows))+'</w:tc>')
        result.append("</w:tr>")
    result.append("</w:tbl>")
    return "".join(result)


def choice_options(options):
    labels = [f"{chr(65+i)}. {value}" for i,value in enumerate(options)]
    if not labels:
        return ""
    if len(labels) <= 4 and all(sum(2 if east_asian_width(c) in ("W","F") else 1 for c in label) <= 18
                                for label in labels):
        width = 9800 // len(labels)
        grid = f'<w:gridCol w:w="{width}"/>' * len(labels)
        cells = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>'
                        + paragraph(label,"Option",keep=True) + '</w:tc>' for label in labels)
        return ('<w:tbl><w:tblPr><w:tblW w:w="9800" w:type="dxa"/>'
                '<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>'+grid+'</w:tblGrid>'
                + '<w:tr><w:trPr><w:cantSplit/></w:trPr>'+cells+'</w:tr></w:tbl>')
    return "".join(paragraph(label,"Option",keep=True) for label in labels)


def material(stimulus, images):
    if not stimulus:
        return ""
    title = paragraph(stimulus["title"],"Instruction",keep=True) if stimulus.get("title") else ""
    if stimulus["type"] == "table":
        return title + table(stimulus["headers"],stimulus["rows"])
    if stimulus["type"] == "diagram":
        index = len(images)+1
        images[f"word/media/geometry{index}.png"] = geometry_png(stimulus)
        caption = f'水平边　{stimulus["width_label"]}　　 垂直边　{stimulus["height_label"]}'
        return title + picture_xml(index) + paragraph(caption,"Option")
    return title + paragraph(stimulus["text"])


def writing_grid(grade):
    columns = 20 if grade<=6 else 24
    rows = 12 if grade<=4 else 18 if grade<=6 else 25 if grade<=9 else 34
    cell_width = 9800 // columns
    borders = "".join(f'<w:{side} w:val="single" w:sz="4" w:color="BAC0C7"/>'
                      for side in ("top","left","bottom","right","insideV","insideH"))
    grid = f'<w:gridCol w:w="{cell_width}"/>' * columns
    cell = f'<w:tc><w:tcPr><w:tcW w:w="{cell_width}" w:type="dxa"/></w:tcPr><w:p/></w:tc>'
    row = (f'<w:tr><w:trPr><w:cantSplit/><w:trHeight w:val="{cell_width}" w:hRule="atLeast"/></w:trPr>'
           + cell * columns + '</w:tr>')
    return (paragraph(f"作文稿纸　每行 {columns} 格","Option",keep=True)
            + '<w:tbl><w:tblPr><w:tblW w:w="9800" w:type="dxa"/><w:tblBorders>'+borders
            + '</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>'+grid
            + '</w:tblGrid>'+row*rows+'</w:tbl>')


def response(item, paper):
    kind = item["kind"]
    if kind == "choice":
        return paragraph("选择　（　　　）","Option")
    if kind in ("oral","practical"):
        return paragraph("观察记录　__________________________________________________","Option")
    if kind == "writing" and paper["subject"] == "chinese":
        return writing_grid(paper["grade"])
    lines = max(1, item["lines"])
    if kind == "draw":
        content = '<w:p><w:pPr><w:spacing w:line="310" w:lineRule="atLeast"/></w:pPr></w:p>' * lines
        return ('<w:tbl><w:tblPr><w:tblW w:w="9800" w:type="dxa"/><w:tblBorders>'
                + "".join(f'<w:{side} w:val="single" w:sz="5" w:color="B5BCC3"/>'
                          for side in ("top","left","bottom","right"))
                + '</w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="9800"/></w:tblGrid>'
                + '<w:tr><w:tc><w:tcPr><w:tcW w:w="9800" w:type="dxa"/></w:tcPr>'
                + content + '</w:tc></w:tr></w:tbl>')
    # A native paragraph bottom border follows page width without relying on glyph metrics.
    ruled = ('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="B8C0C7"/>'
             '<w:between w:val="single" w:sz="4" w:space="1" w:color="B8C0C7"/></w:pBdr>'
             '<w:spacing w:before="0" w:after="22" w:line="330" w:lineRule="atLeast"/></w:pPr></w:p>')
    return ruled * lines


def word_paper(paper):
    teacher = paper["edition"] == "teacher"
    activity = paper.get("assessment_type") == "activity"
    edition = "教师参考" if teacher else "学生活动页" if activity else "学生卷"
    unit = "项任务" if activity else "题"
    scored = paper["total_points"] is not None
    summary = f'{paper["grade_title"]}　{paper["subject_title"]}　{edition}　共 {paper["item_count"]} {unit}'
    if paper.get("edition_number"):
        summary += f'　卷本 V{paper["edition_number"]}'
    if paper.get("duration"):
        summary += f'　{("限时" if paper.get("stage_title")=="冻结试卷" else "建议")} {paper["duration"]} 分钟'
    if scored and not activity:
        summary += f'　满分 {paper["total_points"]} 分'
    elif scored and teacher:
        summary += f'　观察量规 {paper["total_points"]} 分' 
    imprint = edition
    if paper.get("issue"):
        issue = paper["issue"]
        imprint = f'{edition}　·　V{issue["version"]}　·　{issue["code"]}'
    images = {}
    body = [paragraph(paper["title"],"Title"),paragraph(summary,"Meta")]
    if paper.get("issue"):
        body.append(paragraph(f'印发班级 {issue["class_label"]}　　印发号 {issue["code"]}', "Meta", keep=True))
    if not teacher:
        body.append(paragraph("学校 __________________　班级 __________　姓名 ______________"))
    for note in paper.get("notes",[]):
        body.append(paragraph(note,"Normal"))
    if scored and not teacher and paper.get("stage_title")=="冻结试卷":
        # Keep the marking cells wide enough for the teacher to write in a long blueprint.
        sections = paper["sections"]
        for start in range(0,len(sections),6):
            part = sections[start:start+6]
            last = start+len(part)==len(sections)
            labels = [str(i) for i in range(start+1,start+len(part)+1)]
            maxima = [str(s["points"]) for s in part]
            body.append(table(["题组",*labels,*(["总分"] if last else [])],
                              [["分值",*maxima,*([str(paper["total_points"])] if last else [])],
                               ["得分",*([""]*(len(part)+int(last)))]]))
    for section in paper["sections"]:
        score = "" if not scored or (activity and not teacher) else f'　（共 {section["points"]} 分）'
        body.append(paragraph(section["title"]+score,"Section"))
        if section.get("instruction"):
            body.append(paragraph(section["instruction"],"Instruction"))
        body.append(material(section.get("stimulus"),images))
        if teacher and section.get("teacher_script"):
            body.extend([paragraph("教师朗读稿","Instruction"), paragraph(section["teacher_script"])])
        for item in section["items"]:
            score = "" if not scored or (activity and not teacher) else f'（{item["points"]} 分）'
            kind_label = f'〔{item["type_label"]}〕' if item.get("type_label") and section["title"] != item["type_label"] else ""
            body.append(paragraph(f'{item["number"]}. {kind_label}{score}{item["stem"]}',"Q",keep=True))
            body.append(material(item.get("stimulus"),images))
            body.append(choice_options(item.get("options",[])))
            if teacher:
                body.extend([paragraph("参考答案　"+item["answer"],"Key",keep=True),paragraph(("参考解析　" if item.get("source") else "评分参考　")+item["rubric"],"Key")])
                if item.get("source"):
                    body.append(paragraph("教材出处　"+item["source"],"Key"))
                if item.get("quote"):
                    body.append(paragraph(item["quote"],"Key"))
            else:
                body.append(response(item, paper))

    pages = ('<w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
             '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="900" w:right="1053" w:bottom="1000" '
             'w:left="1053" w:header="420" w:footer="440" w:gutter="0"/></w:sectPr>')
    document = (f'<w:document xmlns:w="{W}" xmlns:r="{OFFICE.rstrip("/")}"><w:body>'
                + "".join(body) + pages + "</w:body></w:document>")
    footer = (f'<w:ftr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
              f'<w:r><w:t>{xml(imprint)}　·　第 </w:t></w:r><w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t>'
              '</w:r></w:fldSimple><w:r><w:t> 页</w:t></w:r></w:p></w:ftr>')
    picture_rels = "".join(f'<Relationship Id="pic{i}" Type="{OFFICE}image" Target="media/geometry{i}.png"/>'
                           for i in range(1,len(images)+1))
    rels = (f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{OFFICE}styles" Target="styles.xml"/>'
            f'<Relationship Id="rId2" Type="{OFFICE}footer" Target="footer1.xml"/>{picture_rels}</Relationships>')
    return pack({"word/document.xml":document, "word/styles.xml":styles(teacher), "word/footer1.xml":footer,
                 "word/_rels/document.xml.rels":rels},
                {"word/document.xml":"wordprocessingml.document.main","word/footer1.xml":"wordprocessingml.footer",
                 "word/styles.xml":"wordprocessingml.styles"}, "word/document.xml", png_images=images)
