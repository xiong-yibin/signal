"""生成可编辑的课程报告模板。运行环境需要 python-docx 1.2。"""
import argparse
from pathlib import Path
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def xml(tag, **attributes):
    element = OxmlElement(tag)
    for key, value in attributes.items():
        element.set(qn(key), str(value))
    return element


def math_text(txt):
    run = xml("m:r")
    text = xml("m:t")
    text.text = txt
    run.append(text)
    return run


def subscript(base, index):
    node = xml("m:sSub")
    for tag, content in (("m:e", base), ("m:sub", index)):
        part = xml(tag)
        part.append(math_text(content))
        node.append(part)
    return node


def equations(doc):
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    # 原生分式和上下标使分母、变量和索引可在 Word 中分别编辑。
    def sum_terms(letter):
        return [subscript(letter, "1"), math_text("+"), subscript(letter, "2")]
    for label, numerator, denominator in (
        ("A = ", sum_terms("c"), [math_text("40")]),
        ("R = ", [math_text("8("), *sum_terms("c"), math_text(")")], sum_terms("t")),
    ):
        equation = xml("m:oMath")
        equation.append(math_text(label))
        frac = xml("m:f")
        for tag, content in (("m:num", numerator), ("m:den", denominator)):
            part = xml(tag)
            part.extend(content)
            frac.append(part)
        equation.append(frac)
        p._p.append(equation)
        if label.startswith("A"):
            p.add_run("        ")


def setup():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.4)
    section.top_margin, section.bottom_margin, section.footer_distance = Cm(1.9), Cm(1.9), Cm(.8)
    # 宋体与 Times New Roman 均为本机已注册字体；数学公式用 Cambria Math。
    for name, size, bold, before, after in [
        ("Normal", 12, False, 0, 4), ("Title", 20, True, 0, 8),
        ("Heading 1", 15, True, 8, 5), ("Heading 2", 12, True, 7, 3),
        ("Table text", 10.5, False, 0, 0), ("Table caption", 10, False, 5, 2),
        ("Figure slot", 10, False, 4, 4),
    ]:
        style = (doc.styles[name] if name in doc.styles else
                 doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH))
        style.base_style = None if name == "Normal" else doc.styles["Normal"]
        style.font.size, style.font.bold, style.font.name = Pt(size), bold, "Times New Roman"
        style.font.italic = False
        style.font.color.rgb = RGBColor(0, 0, 0)
        f = style.element.get_or_add_rPr().rFonts
        for attr in list(f.attrib):
            if attr.endswith("Theme") or attr.endswith("theme"):
                del f.attrib[attr]
        f.set(qn("w:eastAsia"), "宋体")
        pf = style.paragraph_format
        pf.line_spacing, pf.space_before, pf.space_after = 1.20, Pt(before), Pt(after)
        if name in ("Table caption", "Title", "Figure slot"):
            pf.alignment = Align.CENTER
        if name == "Table caption":
            pf.keep_with_next = True
        if name in ("Heading 1", "Heading 2", "Title"):
            for border in style.element.xpath("./w:pPr/w:pBdr"):
                border.getparent().remove(border)
    foot = section.footer.paragraphs[0]
    foot.alignment = Align.CENTER
    field = xml("w:fldSimple", **{"w:instr": "PAGE"})
    foot._p.append(field)
    doc.core_properties.title = "声波通信与协议设计实验报告"
    doc.core_properties.author = ""
    return doc


def table(doc, caption, widths, columns, rows):
    doc.add_paragraph(caption, "Table caption")
    tab = doc.add_table(rows=0, cols=len(widths))
    tab.autofit = False
    tab.alignment = 1
    for column, width in zip(tab.columns, widths):
        column.width = Cm(width)
    border = xml("w:tblBorders")
    for side in ("top", "bottom", "left", "right", "insideH", "insideV"):
        border.append(xml("w:" + side, **{"w:val": "single" if side in ("top","bottom") else "nil",
                                           "w:sz": "8", "w:color": "000000"}))
    tab._tbl.tblPr.append(border)
    for idx, data in enumerate([columns, *rows]):
        row = tab.add_row()
        row._tr.get_or_add_trPr().append(xml("w:cantSplit"))
        if idx == 0:
            row._tr.get_or_add_trPr().append(xml("w:tblHeader"))
        for col, (cell, value) in enumerate(zip(row.cells, data)):
            cell.width = Cm(widths[col])
            p = cell.paragraphs[0]
            p.style = "Table text"
            p.alignment = Align.LEFT if col == 0 else Align.CENTER
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.add_run(value).bold = idx == 0
            if idx == 0:
                lines = xml("w:tcBorders")
                lines.append(xml("w:bottom", **{"w:val":"single","w:sz":"4","w:color":"000000"}))
                cell._tc.get_or_add_tcPr().append(lines)
    return tab


def report():
    doc = setup()
    p, h = doc.add_paragraph, doc.add_heading
    p("声波通信与协议设计实验报告", "Title")
    p("成员一［姓名、学号］　　成员二［姓名、学号］　　实验日期［待填］")
    h("一　基础 BFSK 通信", 1)
    h("数据包与调制", 2)
    p("每轮输入恰好 20 个可打印 ASCII 字符。前导码为 0xAA 0x55，其后依次为 20 字节正文和 1 字节正文逐字节异或校验码。每个字节从最高位开始发送。")
    p("基准配置采用 48 kHz 单声道采样。比特 0 和 1 分别映射为 2 kHz 和 3 kHz 正弦信号。每个符号持续 10 ms，占 480 个采样点。184 个符号对应的协议发送时长为 1.840 s。")
    h("自动同步与解调", 2)
    p("接收端在完整录音中滑动 480 点窗口，对 2 kHz 和 3 kHz 载波分别计算正弦、余弦相关分量。两频率的相关能量差按窗内信号能量归一化，再按 16 个已知前导比特的符号累积得分，以估计起始采样点。")
    p("以前导码末尾为第一个正文符号的边界。逐符号比较各候选频率的相关能量，恢复正文及接收校验码，并独立计算正文的异或值。校验失败时保留接收文本。")
    h("真实收发与实验条件", 2)
    p("用两台不同设备经扬声器、空气与麦克风完成收发。逐轮保留完整 rx.wav 的前后静音。七种配置在安静、轻度和较强干扰下分别发送相同的两段不同文本，共 42 轮。")
    table(doc,"表 1　真实收发条件与固定测试文本",[4.7,11.5],["记录项","实际设置"],[
        ("发送端与接收端设备","［设备、接口及音量 / 麦克风增益］"),
        ("收发距离与摆位","［距离（m）、朝向及放置位置］"),
        ("背景噪声","［同一噪声源、播放设备、位置及三档音量］"),
        ("测试 1 的约定原文","HELLO, ACOUSTIC 001!"),
        ("测试 2 的约定原文","Lab #2: FSK test OK!")])
    p("基准组实测示例　［配置、环境及轮次］　起始采样点［　］　XOR［　］").paragraph_format.space_before = Pt(6)
    p("接收文本［　　　　　　　　　］　若未检出或发生误码，记录原始状态与错位字符。")
    p("［插入该轮的收发界面或接收波形，并标注包起点］","Figure slot")
    p("图 1　基准组真实收发示例","Figure slot")
    doc.add_page_break()
    h("二　参数设计与性能分析",1)
    p("下表的参数只作用于正文和校验码。所有配置共用固定的 2FSK、10 ms 前导码。")
    table(doc,"表 2　实验配置及按协议计算的单包时长",[3.1,2.7,3.2,3.6,3.6],
          ["配置","调制","符号时长 / ms","纠错编码","协议时长 / s"],[
        ("Baseline","2FSK","10","无","1.840"),("A1","4FSK","10","无","1.000"),
        ("A2","8FSK","10","无","0.720"),("B1","2FSK","5","无","1.000"),
        ("B2","2FSK","20","无","3.520"),("C1","2FSK","10","三次重复","5.200"),
        ("C2","2FSK","10","汉明 (7,4)","3.100")])
    h("实验一　调制阶数",2)
    p("固定 10 ms、无纠错。2FSK、4FSK、8FSK 在 2～3 kHz 间等距取频率，每符号分别承载 1、2、3 bit。比特组按无符号整数从低频到高频映射。［比较 Baseline、A1、A2 在各环境的指标，结合频率间隔解释差异。］")
    h("实验二　符号时长",2)
    p("固定 2FSK、无纠错。5、10、20 ms 分别对应 240、480、960 点。［比较 B1、Baseline、B2，说明观测窗口和发送时长如何影响两项实测指标。］")
    h("实验三　纠错编码",2)
    p("固定 2FSK 和 10 ms。C1 每比特重复三次，以多数投票还原；C2 将每 4 bit 编为 7 bit，以偶校验综合定位并纠正单比特错误。［结合失败轮次、正确字符数及实际时长，比较三种编码的收益与开销。］")
    h("性能统计",2)
    p("同一配置和环境内，令 c₁、c₂ 为按位置比对后的正确字符数，t₁、t₂ 为两轮 tx.wav 的实际时长（s）。缺失字符计错，未检出包记 0 个正确字符；校验失败仍按位置计数。待测轮次保留为空。字符准确率 A 与有效吞吐率 R（bit/s）为")
    equations(doc)
    p("［选一组填写］正确字符数［　，　］，发送时长［　，　］s，准确率［　］%，有效吞吐率［　］bit/s。")
    doc.add_page_break()
    h("实验结果与图表",2)
    p("从 Results/summary.csv 选取两轮均完成的组合。将 accuracy 乘 100 填入 A 栏（%），将 throughput_bps 填入 R 栏（bit/s）。")
    names=("Baseline","A1","A2","B1","B2","C1","C2")
    table(doc,"表 3　三种环境下的实测结果（A 为准确率，R 为有效吞吐率）",
          [2.7,2.25,2.25,2.25,2.25,2.25,2.25],
          ["配置","安静 A","安静 R","轻度 A","轻度 R","较强 A","较强 R"],
          [(name,"","","","","","") for name in names])
    p("［插入实测后生成的 Results/accuracy.png］","Figure slot")
    p("图 2　七种配置在三种环境下的字符准确率","Figure slot")
    p("［插入实测后生成的 Results/throughput.png］","Figure slot")
    p("图 3　七种配置在三种环境下的有效吞吐率","Figure slot")
    h("综合性能分析与设计",2)
    p("1. 各项设计的性能贡献　［分别指出各环境下影响最大的因素，用准确率的百分点差和吞吐率差支持判断。］")
    p("2. 吞吐量与抗噪能力的权衡　［举出具体配置与环境，结合实际发送时长和字符误码情况说明代价。］")
    p("3. 均衡通信系统设计　［给出调制阶数、符号时长、纠错方式与适用场景。若提出新的组合，说明推断依据和未验证部分。］")
    h("三　成员分工与 AI 辅助说明",1)
    p("成员一［姓名、负责内容及核验记录］　　成员二［姓名、负责内容及核验记录］")
    p("AI 参与了项目代码、测试及报告模板的编写。［成员按实际情况补充工具、指导方式、复核工作及真实设备实验的执行者，并按课程要求修订。］")
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("report_template.docx"))
    args = parser.parse_args()
    # 用户可直接编辑 Word。重建时指定新文件名，以保护已填写的报告。
    if args.output.exists():
        parser.error(f"文件已存在，请指定新文件名：{args.output}")
    report().save(args.output)
