"""Small print-ready grayscale geometry diagrams. Dimensional labels remain editable in the caption."""
import re
import struct
import zlib


_DIGITS = {
    "0":["111","101","101","101","111"],"1":["010","110","010","010","111"],
    "2":["111","001","111","100","111"],"3":["111","001","111","001","111"],
    "4":["101","101","111","001","001"],"5":["111","100","111","001","111"],
    "6":["111","100","111","101","111"],"7":["111","001","010","010","010"],
    "8":["111","101","111","101","111"],"9":["111","101","111","001","111"],
    ".":["000","000","000","000","010"],"A":["010","101","111","101","101"],"B":["110","101","110","101","110"],
}


def geometry_png(stimulus):
    width, height = 560, 208
    pixels = [bytearray([255])*width for _ in range(height)]

    def line(x1,y1,x2,y2,ink=44,thickness=3):
        steps = max(abs(x2-x1),abs(y2-y1),1)
        for pos in range(steps+1):
            x = x1+round((x2-x1)*pos/steps)
            y = y1+round((y2-y1)*pos/steps)
            for yy in range(y,y+thickness):
                pixels[yy][x:x+thickness] = bytes([ink])*thickness

    def draw_label(x,y,label,fallback):
        match = re.fullmatch(r"\s*(\d{1,4}(?:\.\d{1,2})?)\s*(?:cm|mm|m|米|毫米|厘米)?\s*",str(label))
        text = match.group(1) if match else fallback
        x -= 6*len(text)
        for char in text:
            for row,bits in enumerate(_DIGITS[char]):
                for col,bit in enumerate(bits):
                    if bit=="1":
                        line(x+col*3,y+row*3,x+col*3,y+row*3)
            x += 12

    left,top,right,bottom = 140,18,422,158
    line(left,top,left,bottom)
    line(left,bottom,right,bottom)
    if stimulus["shape"]=="right_triangle":
        line(left,top,right,bottom)
        line(left,bottom-18,left+18,bottom-18)
        line(left+18,bottom-18,left+18,bottom)
    elif stimulus["shape"]=="rectangle":
        line(left,top,right,top)
        line(right,top,right,bottom)
    else:
        raise ValueError("几何图形类型无效。")
    draw_label((left+right)//2,bottom+16,stimulus["width_label"],"A")
    draw_label(left-40,(top+bottom)//2-6,stimulus["height_label"],"B")

    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    rows = b"".join(b"\0"+row for row in pixels)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,8,0,0,0,0))
            + chunk(b"IDAT",zlib.compress(rows,9)) + chunk(b"IEND",b""))


def picture_xml(index):
    a="http://schemas.openxmlformats.org/drawingml/2006/main"
    pic="http://schemas.openxmlformats.org/drawingml/2006/picture"
    wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    cx,cy=3262000,1211600
    return (f'<w:p><w:pPr><w:keepNext/></w:pPr><w:r><w:drawing><wp:inline xmlns:wp="{wp}">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{index}" name="几何题图 {index}"/>'
            f'<a:graphic xmlns:a="{a}"><a:graphicData uri="{pic}"><pic:pic xmlns:pic="{pic}">'
            f'<pic:nvPicPr><pic:cNvPr id="0" name="几何题图"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="pic{index}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
