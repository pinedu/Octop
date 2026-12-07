#!/usr/bin/env python3
"""GB/T 9704 版式模块（daily-report-builder）

自建 OOXML 骨架（不依赖 docx 模板），全部版式参数按公文规范内联声明：

  页面    A4 210×297mm；页边距 上37 下35 左28 右26mm；版心宽 156mm = 8844 twips
  正文    仿宋_GB2312 三号16pt，固定行距 28pt，首行缩进 2 字(32pt)，两端对齐，
          西文 Times New Roman
  一级    黑体三号，不加粗
  二级    楷体_GB2312 三号，加粗
  三级    仿宋_GB2312 三号，加粗
  表格    宋体 9pt（密集表 8.5pt）；表头 D9D9D9 灰底 + 黑体；列宽合计 8844；
          表头行 tblHeader 跨页重复；全框线 0.5pt 黑
  信号灯  绿 C6EFCE / 橙 FFEB9C / 红 FFC7CE（配深色同系字色）
  页眉    项目简称 + 报告名，宋体小五，加下划线；首页不同（封面无页眉页脚）
  页脚    单行：居中「— n —」+ 右侧「数据支持：单位名」（制表位实现）
  分页    2 处：封面后 / 结论页后（2026-11-04 起无附件）
"""

import os
import zipfile

# ----------------------------- 版式常量 -----------------------------

MM = 56.6929                     # 1mm → twips
W_TOTAL = 8844                   # 版心宽 156mm（表格列宽合计固定值）

F_FS = "仿宋_GB2312"             # 正文 / 三级标题
F_KAI = "楷体_GB2312"            # 二级标题
F_HEI = "黑体"                   # 标题 / 表头
F_SONG = "宋体"                  # 表格正文 / 页眉页脚
F_LATIN = "Times New Roman"      # 西文

SZ_Y1, SZ_Y2 = 52, 44            # 一号 26pt / 二号 22pt
SZ_S3 = 32                       # 三号 16pt（正文、标题）
SZ_S4, SZ_S5 = 28, 24            # 四号 14pt / 小五 18? （见下）
SZ_TBL, SZ_TBL_D = 18, 17        # 表格 9pt / 密集表 8.5pt
SZ_NOTE = 18                     # 表注小五 9pt
SZ_HF = 18                       # 页眉页脚小五 9pt

LINE_BODY = 560                  # 固定行距 28pt = 560 twips
IND_2CH = 640                    # 首行缩进 2 字 = 32pt = 640 twips

C_BLACK, C_RED = "000000", "C00000"
C_GRAY = "595959"
C_HEAD_FILL = "D9D9D9"           # 表头灰底
OK_FILL, OK_TXT = "C6EFCE", "006100"
WARN_FILL, WARN_TXT = "FFEB9C", "9C6500"
BAD_FILL, BAD_TXT = "FFC7CE", "9C0006"


def status_light(status):
    """状态 → (底色, 字色, 类别)。绿=达标，橙=预警/整改，红=未达标/违规。"""
    s = str(status or "")
    if any(k in s for k in ("预警", "限期整改", "待完善")):
        return WARN_FILL, WARN_TXT, "warn"
    if any(k in s for k in ("否", "不达标", "未达标", "严重违规", "未落实", "未缴纳", "未签订")):
        return BAD_FILL, BAD_TXT, "bad"
    if s in ("是", "达标", "已达标"):
        return OK_FILL, OK_TXT, "ok"
    return WARN_FILL, WARN_TXT, "warn"


# ----------------------------- 原子构件 -----------------------------

def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def run(text, font=F_FS, sz=SZ_S3, bold=False, color=None, u=False,
        spacing=None, latin=None):
    """文本 run。中文走 eastAsia，西文走 ascii（默认 Times New Roman）。"""
    lat = latin or (font if font != F_FS else F_LATIN)
    rpr = (f'<w:rPr><w:rFonts w:ascii="{lat}" w:hAnsi="{lat}" '
           f'w:eastAsia="{font}" w:cs="{lat}" w:hint="eastAsia"/>')
    if bold:
        rpr += '<w:b/><w:bCs/>'
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    if spacing:
        rpr += f'<w:spacing w:val="{spacing}"/>'
    rpr += f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>'
    if u:
        rpr += '<w:u w:val="single"/>'
    rpr += '</w:rPr>'
    return f'<w:r>{rpr}<w:t xml:space="preserve">{_esc(text)}</w:t></w:r>'


def para(content, jc=None, before=0, after=0, line=LINE_BODY, rule="exact",
         first_chars=None, ind_left=None, ind_right=None, shd=None,
         pbdr=None, keep_next=False, page_break=False, tabs=None,
         snap=False):
    """段落构件。content 为 run 串。line=None 表示不设行距（走默认单倍）。"""
    p = '<w:pPr>'
    if keep_next:
        p += '<w:keepNext/>'
    if page_break:
        p += '<w:pageBreakBefore/>'
    if pbdr:
        p += pbdr
    if shd:
        p += f'<w:shd w:val="{shd}" w:fill="auto"/>'
    if tabs:
        p += tabs
    p += '<w:autoSpaceDE w:val="0"/><w:autoSpaceDN w:val="0"/>'
    if line:
        p += f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="{rule}"/>'
    else:
        p += f'<w:spacing w:before="{before}" w:after="{after}"/>'
    if first_chars or ind_left or ind_right:
        p += '<w:ind'
        if first_chars:
            p += f' w:firstLineChars="{int(first_chars * 100)}" w:firstLine="{int(first_chars * 320)}"'
        if ind_left:
            p += f' w:left="{ind_left}"'
        if ind_right:
            p += f' w:right="{ind_right}"'
        p += '/>'
    if jc:
        p += f'<w:jc w:val="{jc}"/>'
    p += '</w:pPr>'
    return f'<w:p>{p}{content}</w:p>'


def blank(n=1, line=LINE_BODY):
    return ''.join(para('', line=line) for _ in range(n))


# ----------------------------- 标题层级 -----------------------------

def h1(num, text, page_break=False):
    """一级「一、」：黑体三号，不加粗。"""
    return para(run(f"{num}、{text}", font=F_HEI, sz=SZ_S3, bold=False, color=C_BLACK),
                before=280, after=140, keep_next=True, page_break=page_break)


def h2(text):
    """二级「（一）」：楷体_GB2312 三号，加粗，首行缩进 2 字。"""
    return para(run(text, font=F_KAI, sz=SZ_S3, bold=True, color=C_BLACK),
                before=120, after=60, first_chars=2, keep_next=True)


def h3(num, text):
    """三级「1.」：仿宋_GB2312 三号，加粗，首行缩进 2 字。"""
    return para(run(f"{num}. {text}", font=F_FS, sz=SZ_S3, bold=True, color=C_BLACK),
                before=80, after=40, first_chars=2, keep_next=True)


def body(text, after=0, before=0):
    """正文：仿宋_GB2312 三号，固定 28pt，首行缩进 2 字，两端对齐。
    已是 <w:r> 构造串的直接透传，纯文本才包 run。"""
    if not (isinstance(text, str) and text.lstrip().startswith("<w:r")):
        text = run(text, font=F_FS, sz=SZ_S3, color=C_BLACK)
    return para(text, jc="both", before=before, after=after, first_chars=2)


# ----------------------------- 表格 -----------------------------

def tbl_borders(color=C_BLACK, sz=4):
    return ('<w:tblBorders>' + ''.join(
        f'<w:{k} w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        + '</w:tblBorders>')


def tc(content, w, fill=None, jc="center", bold=False, font=F_SONG, sz=SZ_TBL,
       color=C_BLACK, valign="center"):
    shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ''
    if not (isinstance(content, str) and content.lstrip().startswith("<w:r")):
        content = run(content, font=font, sz=sz, bold=bold, color=color)
    p = ('<w:p><w:pPr><w:spacing w:before="20" w:after="20" w:line="240" '
         'w:lineRule="auto"/>'
         f'<w:jc w:val="{jc}"/></w:pPr>{content}</w:p>')
    return (f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}'
            f'<w:vAlign w:val="{valign}"/></w:tcPr>{p}</w:tc>')


def thead(cells, w):
    """表头行：灰底 D9D9D9 + 黑体，跨页重复。"""
    tr = ''.join(tc(t, w[i], fill=C_HEAD_FILL, bold=False, font=F_HEI)
                 for i, t in enumerate(cells))
    return f'<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{tr}</w:tr>'


def trow(cells, w, fills=None, jcs=None, colors=None, fonts=None, sz=SZ_TBL):
    tr = ''
    for i, t in enumerate(cells):
        tr += tc(t, w[i],
                 fill=(fills[i] if fills else None),
                 jc=(jcs[i] if jcs else "center"),
                 color=(colors[i] if colors else C_BLACK),
                 font=(fonts[i] if fonts else F_SONG),
                 sz=sz)
    return f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{tr}</w:tr>'


def table(rows_xml, widths, sz=SZ_TBL, cell_mar=(28, 85, 28, 85), borders=True):
    t, b, left, r = cell_mar
    return ('<w:tbl><w:tblPr>'
            f'<w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
            '<w:jc w:val="center"/>'
            + (tbl_borders() if borders else
               '<w:tblBorders>' + ''.join(
                   f'<w:{k} w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
                   for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
               + '</w:tblBorders>')
            + '<w:tblLayout w:type="fixed"/>'
            f'<w:tblCellMar><w:top w:w="{t}" w:type="dxa"/><w:left w:w="{left}" w:type="dxa"/>'
            f'<w:bottom w:w="{b}" w:type="dxa"/><w:right w:w="{r}" w:type="dxa"/></w:tblCellMar>'
            '</w:tblPr><w:tblGrid>'
            + ''.join(f'<w:gridCol w:w="{x}"/>' for x in widths)
            + '</w:tblGrid>' + rows_xml + '</w:tbl>')


def tcap(text):
    """表题：黑体五号（10.5pt）居中，与表同页（行距按字高收紧，不占正文 28pt）。"""
    return para(run(text, font=F_HEI, sz=21, bold=False, color=C_BLACK),
                jc="center", before=150, after=50, keep_next=True, line=340)


def tnote(text):
    """表注：宋体小五，左对齐不缩进，行距 15pt。"""
    return para(run(text, font=F_SONG, sz=SZ_NOTE, color=C_GRAY),
                jc="left", before=40, after=100, line=300)


def tbl_spacer():
    """表后留白（表格不能作为文档/单元格收尾，Word 也需段间弹性）。"""
    return para('', line=120, after=0)


# ----------------------------- 页眉页脚 -----------------------------

NS_W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
XMLDECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'


def header_xml(text=""):
    """默认页眉：项目简称 + 报告名，宋体小五，加下划线。"""
    if not text:
        return f'{XMLDECL}<w:hdr {NS_W}><w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p></w:hdr>'
    p = para(run(text, font=F_SONG, sz=SZ_HF, u=True, color=C_BLACK),
             jc="center", before=0, after=0, line=None)
    return f'{XMLDECL}<w:hdr {NS_W}>{p}</w:hdr>'


def footer_xml(page_field=True, right_text=""):
    """默认页脚：单行，居中「— n —」+ 右侧「数据支持：单位名」（制表位定位）。"""
    if not page_field and not right_text:
        return f'{XMLDECL}<w:ftr {NS_W}><w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p></w:ftr>'
    tabs = (f'<w:tabs><w:tab w:val="center" w:pos="{W_TOTAL // 2}"/>'
            f'<w:tab w:val="right" w:pos="{W_TOTAL}"/></w:tabs>')
    content = run("\t— ", font=F_SONG, sz=SZ_HF, color=C_BLACK)
    content += ('<w:fldSimple w:instr=" PAGE  \\* MERGEFORMAT ">'
                + run("1", font=F_SONG, sz=SZ_HF, color=C_BLACK) + '</w:fldSimple>')
    content += run(" —", font=F_SONG, sz=SZ_HF, color=C_BLACK)
    if right_text:
        content += run(f"\t{right_text}", font=F_SONG, sz=SZ_HF, color=C_BLACK)
    p = para(content, jc="left", before=0, after=0, line=None, tabs=tabs)
    return f'{XMLDECL}<w:ftr {NS_W}>{p}</w:ftr>'


# ----------------------------- 骨架 -----------------------------

STYLES = XMLDECL + f'''<w:styles {NS_W}>
<w:docDefaults><w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="仿宋_GB2312" w:cs="Times New Roman"/>
<w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:line="560" w:lineRule="exact"/><w:jc w:val="both"/></w:pPr></w:pPrDefault>
</w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>
<w:qFormat/><w:pPr><w:spacing w:line="560" w:lineRule="exact"/></w:pPr>
<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="仿宋_GB2312"/><w:sz w:val="32"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>
<w:tblPr><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/>
<w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>'''

SETTINGS = XMLDECL + f'''<w:settings {NS_W}>
<w:zoom w:percent="100"/><w:defaultTabStop w:val="420"/>
<w:characterSpacingControl w:val="compressPunctuation"/>
<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>
</w:settings>'''

FONT_TABLE = XMLDECL + f'''<w:fonts {NS_W}>
<w:font w:name="Times New Roman"><w:charset w:val="00"/><w:family w:val="roman"/><w:pitch w:val="variable"/></w:font>
<w:font w:name="仿宋_GB2312"><w:charset w:val="86"/><w:family w:val="modern"/><w:pitch w:val="fixed"/></w:font>
<w:font w:name="楷体_GB2312"><w:charset w:val="86"/><w:family w:val="modern"/><w:pitch w:val="fixed"/></w:font>
<w:font w:name="黑体"><w:charset w:val="86"/><w:family w:val="modern"/><w:pitch w:val="fixed"/></w:font>
<w:font w:name="宋体"><w:charset w:val="86"/><w:family w:val="auto"/><w:pitch w:val="variable"/></w:font>
</w:fonts>'''

RELS_ROOT = XMLDECL + '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>'''

DOC_RELS = XMLDECL + '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/fontTable" Target="fontTable.xml"/>
<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header2.xml"/>
<Relationship Id="rId6" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
<Relationship Id="rId7" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer2.xml"/>
</Relationships>'''

CONTENT_TYPES = XMLDECL + '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
<Override PartName="/word/fontTable.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"/>
<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
<Override PartName="/word/header2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
<Override PartName="/word/footer2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>'''

SECT_PR = ('<w:sectPr>'
           '<w:headerReference w:type="default" r:id="rId4"/>'
           '<w:headerReference w:type="first" r:id="rId5"/>'
           '<w:footerReference w:type="default" r:id="rId6"/>'
           '<w:footerReference w:type="first" r:id="rId7"/>'
           '<w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="2098" w:right="1474" w:bottom="1985" w:left="1588" '
           'w:header="851" w:footer="992" w:gutter="0"/>'
           '<w:cols w:space="425"/>'
           '<w:titlePg/>'
           '<w:docGrid w:type="none" w:linePitch="312"/>'
           '</w:sectPr>')


def document_xml(body_content):
    return (XMLDECL + f'<w:document {NS_W}><w:body>'
            + body_content + SECT_PR + '</w:body></w:document>')


def core_xml(title, author="", subject=""):
    return XMLDECL + f'''<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>{_esc(title)}</dc:title><dc:creator>{_esc(author)}</dc:creator>
<cp:lastModifiedBy>{_esc(author)}</cp:lastModifiedBy><dc:subject>{_esc(subject)}</dc:subject>
</cp:coreProperties>'''


def write_docx(out_path, body_content, header_text="", footer_right=""):
    """自建 docx 包：正文 + 页眉页脚 + 样式 + 设置 + 字体表。首页不同（封面无页眉页脚）。"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    parts = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": RELS_ROOT,
        "word/_rels/document.xml.rels": DOC_RELS,
        "word/document.xml": document_xml(body_content),
        "word/styles.xml": STYLES,
        "word/settings.xml": SETTINGS,
        "word/fontTable.xml": FONT_TABLE,
        "word/header1.xml": header_xml(header_text),
        "word/header2.xml": header_xml(""),          # 首页页眉：空
        "word/footer1.xml": footer_xml(True, footer_right),
        "word/footer2.xml": footer_xml(False, ""),   # 首页页脚：空
        "docProps/core.xml": core_xml(header_text, ""),
    }
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data.encode("utf-8"))
