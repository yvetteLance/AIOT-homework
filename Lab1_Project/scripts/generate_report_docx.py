"""Populate the Lab 1 Word report template with verified crawl data, ABM outputs,
figures (Fig 1–4), and hardware/software/industrial design guidelines.

Reads the blank template without modifying it and writes the completed report
to a new .docx file alongside the course materials.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from common import DATA_PROCESSED_DIR, OUTPUTS_DIR

TEMPLATE_PATH = Path(r"D:\tencent file\AIOT智能体系统设计\Lab 1- ESP32多模态随身设备市场分析与产品规划（空白样板）.docx")
OUTPUT_DOCX_PATH = Path(r"D:\tencent file\AIOT智能体系统设计\Lab 1- ESP32多模态随身设备市场分析与产品规划（林嘉蕙_完成版）.docx")


def set_run_font(run, size_pt: float = 10.5, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = "宋体"
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = rPr.makeelement(qn("w:rFonts"), {})
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:eastAsia"), "宋体")
    rFonts.set(qn("w:ascii"), "Calibri")
    rFonts.set(qn("w:hAnsi"), "Calibri")


def replace_paragraph(paragraph, text: str, size_pt: float = 10.5, bold: bool = False) -> None:
    paragraph.clear()
    run = paragraph.add_run(text)
    set_run_font(run, size_pt=size_pt, bold=bold, color=RGBColor(0x1A, 0x20, 0x2C))


def remove_paragraph(paragraph) -> None:
    p = paragraph._element
    parent = p.getparent()
    if parent is not None:
        parent.remove(p)


def insert_image_after(anchor_paragraph, image_path: Path, caption_text: str, width_inches: float = 5.9) -> None:
    """Insert an image paragraph followed by a centered caption paragraph after anchor_paragraph."""
    # 先插入图题，再在 anchor 后插入图片，这样顺序是 anchor -> image -> caption
    cap_p = anchor_paragraph.insert_paragraph_before("")
    # 用 XML 移动使新段落位于 anchor 之后
    anchor_el = anchor_paragraph._element
    cap_el = cap_p._element
    anchor_el.addnext(cap_el)
    cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap_run = cap_p.add_run(caption_text)
    set_run_font(cap_run, size_pt=9.5, bold=True, color=RGBColor(0x2D, 0x37, 0x48))

    img_p = anchor_paragraph.insert_paragraph_before("")
    img_el = img_p._element
    anchor_el.addnext(img_el)
    img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    img_run = img_p.add_run()
    img_run.add_picture(str(image_path), width=Inches(width_inches))


def fill_table_body(table, rows_data: list[list[str]], font_size: float = 9.0) -> None:
    """Fill table body rows (preserving row 0 header and row 1 border/cell formatting)."""
    # 删除除表头外多余行，或复制第 1 行结构补足行数
    while len(table.rows) - 1 < len(rows_data):
        template_tr = copy.deepcopy(table.rows[1]._tr)
        table._tbl.append(template_tr)
    while len(table.rows) - 1 > len(rows_data):
        tr = table.rows[-1]._tr
        table._tbl.remove(tr)

    for r_idx, row_vals in enumerate(rows_data, start=1):
        row = table.rows[r_idx]
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            p = cell.paragraphs[0]
            p.clear()
            run = p.add_run(str(val))
            set_run_font(run, size_pt=font_size, bold=False, color=RGBColor(0x1A, 0x20, 0x2C))
            for extra_p in cell.paragraphs[1:]:
                remove_paragraph(extra_p)


def main() -> None:
    with open(DATA_PROCESSED_DIR / "abm_results_summary.json", encoding="utf-8") as f:
        abm = json.load(f)
    with open(DATA_PROCESSED_DIR / "data_quality_report.json", encoding="utf-8") as f:
        dq = json.load(f)

    doc = Document(str(TEMPLATE_PATH))
    p = doc.paragraphs
    t = doc.tables

    # 1. 基本信息表 T0
    # T0: 6x4 | ['课程名称', 'AIOT智能体系统设计', '班级', '设计学']
    # Row 3: ['组员及分工', '林嘉蕙'] -> 补全分工描述
    # Row 4: ['实验日期', '', '指导教师', '']
    t[0].rows[3].cells[1].paragraphs[0].clear()
    r_div = t[0].rows[3].cells[1].paragraphs[0].add_run("林嘉蕙（独立完成数据采集、清洗分析、ABM建模推演、设计与报告编制）")
    set_run_font(r_div, size_pt=10.0)
    t[0].rows[4].cells[1].paragraphs[0].clear()
    r_date = t[0].rows[4].cells[1].paragraphs[0].add_run("2026年11月27日")
    set_run_font(r_date, size_pt=10.0)

    # 2. 一、实验目的 (P008–P011)
    replace_paragraph(p[8], "1. 面向多模态 AIoT 随身设备，构建涵盖电商平台（淘宝、京东、微雪电子）、技术社区（GitHub、知乎、21IC）、行业资讯与元器件平台的合规数据采集与清洗管线，量化研判 ESP32、STM32、nRF52840 与 RP2040 四大技术路线现状。")
    replace_paragraph(p[9], "2. 结合 jieba 分词与高频痛点词典提取用户核心诉求与差评槽点，建立从“用户需求—核心元器件 BOM—整机约束指标”的量化映射关系。")
    replace_paragraph(p[10], "3. 基于 Mesa 3.5.4 框架搭建包含竞品、消费者、供应链与技术稳定性四类主体的 ABM 仿真模型，通过 1000 轮蒙特卡洛推演与屏幕尺寸敏感性实验，科学比选三套差异化设计方案。")
    replace_paragraph(p[11], "4. 立足工业与交互设计视角，针对 ABM 优选方案输出参数自洽、可执行落地的硬件电路、嵌入式软件及结构外观设计规范，为后续小智/AIoT 随身终端样机打样提供依据。")

    # 3. 二、表1 实验环境与工具清单 (T1)
    t1_rows = [
        ["开发与运行环境", "TRAE IDE + Python 3.13.0 (独立 venv)", "全流程代码开发、数据清洗、ABM 仿真与图表输出"],
        ["静态爬取与解析", "requests 2.34.2 / beautifulsoup4 4.15.0", "抓取 GitHub API、乐鑫官网、21IC、与非网及微雪静态元信息"],
        ["动态页面采集", "selenium 4.54.0 (Edge) + 内置可见浏览器", "渲染微雪电子 Ajax 动态价格；人工登录后合规采集淘宝/京东/知乎"],
        ["数据清洗与分词", "pandas 3.1.1 / numpy 2.5.5 / jieba 0.42.1", "跨源去重、噪声过滤、价格数值解析、痛点词频与情感倾向分析"],
        ["ABM 仿真与绘图", "mesa 3.5.4 / matplotlib 3.11.2 / python-docx 1.2.0", "四主体 ABM 建模、1000 轮蒙特卡洛推演、统计绘图与报告生成"],
        ["元器件与选型库", "乐鑫官网 / 立创商城 / 微雪电子资料库", "ESP32-S3、传感器、显示屏与电源管理芯片参数及参考单价核验"],
    ]
    fill_table_body(t[1], t1_rows, font_size=9.0)

    # 4. 三、表2 数据源与爬取策略 (T2)
    t2_rows = [
        ["电商平台(主流零售)", "淘宝 (s.taobao.com / item.taobao.com)", "型号、主控、配置、售价、销量、评分、痛点", "2026-11-27 15:50–16:05", "可见浏览器人工登录 + DOM 提取(5×5 检索)"],
        ["电商平台(主流零售)", "京东 (search.jd.com)", "型号、主控、配置、售价、销量、好评率", "2026-11-27 16:21", "可见浏览器检索提取(5×5 精确命中)"],
        ["电商平台(开源硬件)", "微雪电子 (waveshare.net/shop/)", "板卡型号、硬件规格、Ajax 动态售价", "2026-11-27 15:27–15:28", "Selenium 4.54.0 + Edge 无头渲染"],
        ["技术社区(开源/问答)", "GitHub API / 知乎 (zhihu.com/search)", "开源方案、用户群体、使用场景、优缺点与痛点", "2026-11-27 14:50 / 16:56", "requests + 可见浏览器检索(知乎 20 篇脱敏)"],
        ["行业公开报告/资讯", "乐鑫官网新闻室 / 与非网 / 21IC", "AIoT 生态动态、边缘 AI、芯片与市场趋势", "2026-11-27 14:51", "requests + BeautifulSoup4 (14 条)"],
        ["元器件平台", "乐鑫官网 / 微雪模块页 / 立创商城", "主控、语音、图像、温湿度、姿态、屏幕及电源 BOM", "2026-11-27 14:51–14:52", "requests + BeautifulSoup4 + 人工核价"],
    ]
    fill_table_body(t[2], t2_rows, font_size=8.5)

    # 5. 3.2 合规与脱敏措施 (P023–P025)
    replace_paragraph(p[23], "（1）robots.txt 校验与平台合规筛选：脚本在请求前先调用 RobotFileParser 检测目标站点 robots.txt。实测表明淘宝、拼多多、CSDN 明确声明禁止爬虫抓取（disallowed by robots.txt），电子发烧友与 DigiKey 返回 HTTP 403，Seeed Studio 无头访问触发人机验证，均已记录于 platform_compliance_log.csv 并严格跳过，不编写任何破解或绕过代码。")
    replace_paragraph(p[24], "（2）礼貌限速与人工授权访问：自动脚本（GitHub API、微雪电子、乐鑫官网、与非网、21IC、立创商城）严格控制同域名请求间隔 ≥1.5 秒并设置教学研究标识 User-Agent；淘宝、京东、知乎页面由本人在可见浏览器亲自登录确认后提取公开商品与讨论信息，遇到详情页局部“访问异常提示”时立即中止。")
    replace_paragraph(p[25], "（3）隐私脱敏与教学声明：通过 common.py 的正则与哈希脱敏函数过滤手机号、邮箱、@用户名及联系方式，人工整理的知乎与淘宝评价均剔除作者/买家昵称与主页链接。本实验采集的全部数据仅用于《AIOT智能体系统设计》课程教学与产品规划研究，不作商业传播。")

    # 6. 3.3 原始数据样例 (P028–P030)
    replace_paragraph(p[28], "完整原始数据已作为实验附录提交（位于 Lab1_Project/data/raw/ 目录），包含：taobao_competitors_raw.csv（25 条）、jd_competitors_raw.csv（25 条）、selenium_competitors_raw.csv（7 条）、github_competitors_raw.csv（2 条）、zhihu_reviews_raw.csv（20 条）、industry_reports_raw.csv（14 条）及 bom_components_raw.csv（8 条）。")
    replace_paragraph(p[29], "代表性原始数据样例（字段依次为：产品型号 | 主控芯片 | 多模态功能 | 售价 | 销量/评价 | 来源平台 | 采集时间）：\n"
                             "① 微雪 ESP32-S3 2.06寸AMOLED穿戴手表 | ESP32-S3 | AI语音交互+AMOLED触控+6轴IMU | 182.16元 | 400+ | 淘宝 | 2026-11-27 16:05\n"
                             "② 泽杰 ESP32-S3-N16R8小智桌宠核心板 | ESP32-S3 | AI小智/桌宠语音交互 | 28.56元 | 6000+/99%好评 | 京东 | 2026-11-27 16:21\n"
                             "③ ESP32-S3-Touch-LCD-1.85C-BOX | ESP32-S3 | 语音交互+触控显示+带壳随身 | ¥199.98 | 官网直售 | 微雪电子 | 2026-11-27 15:27")
    replace_paragraph(p[30], "④ 导师电子 STM32 智能浇花监测成品 | STM32 | 温湿度/光照/CO2传感+OLED+WiFi | 152元 | 500+ | 淘宝 | 2026-11-27 16:05\n"
                             "⑤ 东乔良 nRF52840-Dongle 无线适配器 | nRF52840 | BLE/Thread/Zigbee/ANT | 95元 | 200+/100%好评 | 京东 | 2026-11-27 16:21\n"
                             "⑥ 微雪 RP2040-LCD-1.28 | RP2040 | 1.28寸圆形LCD+6轴IMU(无无线) | ¥88.88 | 官网直售 | 微雪电子 | 2026-11-27 15:28")

    # 7. 四、4.1 表3 竞品数据对比 (T3) & 结论 (P037–P039) + 图1
    t3_rows = [
        ["微雪ESP32-S3-2.06寸AMOLED手表", "ESP32-S3", "AI语音+AMOLED触控+6轴IMU", "手表式(未标mm/g)", "¥182.16", "电商成品", "400+ (淘宝)"],
        ["虾哥小智AI语音成品套件", "ESP32", "语音唤醒+AI对话+屏幕", "便携套件(未标mm/g)", "¥28.80", "电商成品", "900+ (淘宝)"],
        ["ESP32-S3-Touch-LCD-1.85C-BOX", "ESP32-S3", "语音+1.85寸触控+带壳随身", "带壳一体(未标mm/g)", "¥199.98", "官网直售", "官网未公开 (微雪)"],
        ["泽杰ESP32-S3-N16R8小智核心板", "ESP32-S3", "AI小智/桌宠语音交互底板", "核心板(未标mm/g)", "¥28.56", "99%好评(2000+)", "6000+ (京东)"],
        ["ESP32-CAM-OV5640-5MP", "ESP32", "5MP图像采集+Wi-Fi图传", "微型模组(未标mm/g)", "¥5.20", "基础模组", "100+ (淘宝)"],
        ["导师电子STM32环境监测成品", "STM32", "温湿度/CO2/光照+OLED+WiFi", "桌面套件(偏大)", "¥152.00", "教学成品", "500+ (淘宝)"],
        ["DZQJ STM32F103C8T6高配套件", "STM32", "基础传感+显示(无原生无线)", "实验套件(偏大)", "¥130.00", "95%好评(1000+)", "1000+ (京东)"],
        ["东乔良nRF52840-Dongle", "nRF52840", "BLE5.0/Thread/Zigbee/ANT", "U盘式微型", "¥95.00", "100%好评(88)", "200+ (京东)"],
        ["RP2040-LCD-1.28", "RP2040", "1.28寸圆形LCD+6轴(无无线)", "圆形表盘(无壳)", "¥88.88", "官网直售", "官网未公开 (微雪)"],
        ["LOBOROBOT RP2040 Pico(焊针)", "RP2040", "MicroPython通用控制(无无线)", "标准Pico板型", "¥19.80", "95%好评(1000+)", "2000+ (京东)"],
    ]
    fill_table_body(t[3], t3_rows, font_size=8.5)

    replace_paragraph(p[37], f"本次共采集原始竞品记录 {dq['raw_rows']} 条，过滤淘宝长词模糊匹配引入的非目标芯片噪声 {dq['noise_filtered']} 条与跨关键词/跨平台重复记录 {dq['dedup_removed']} 条后，获得 {dq['clean_rows']} 条清洗后有效竞品（覆盖 ESP32-S3 15款、STM32 12款、RP2040 11款、nRF52840 6款、ESP32 5款）。")
    replace_paragraph(p[38], "市场分档与芯片对比结论：（1）市场明显分为三档——30～50 元入门极简语音/裸板套件（缺屏幕、缺视觉或无外壳）、70～150 元中端集成多模态方案、180～300 元以上高端成品与教学实验箱；（2）主控对比显示，STM32 与 RP2040 原生缺乏 Wi-Fi/BLE 无线能力且多偏桌面套件，nRF52840 蓝牙功耗极低但算力薄弱难以兼顾视觉与语音预处理，ESP32 基础版无向量加速指令且缺少大 PSRAM 缓冲。")
    replace_paragraph(p[39], "本产品切入方向：选用 ESP32-S3（双核 LX7 240MHz + 矢量 ML 指令集 + Wi-Fi/BLE5.0）切入百元内（99元）中端空白带，在单机同时补齐“语音+视觉+环境+姿态+小屏+一体化轻量外壳+10小时续航”，形成强差异化竞争优势。")
    insert_image_after(p[39], OUTPUTS_DIR / "fig1_competitor_analysis.png", "图1  各主控芯片竞品样本分布与用户反馈核心痛点分布图", width_inches=6.0)

    # 8. 4.2 表4 用户需求与痛点汇总 (T4)
    t4_rows = [
        ["痛点：开源/扩展性不足（32次）", "知乎/淘宝高频反映新手文档门槛高、缺少接线烧录视频、无原生无线或引脚未预留", "预留通用 GPIO/I2C/SPI 拓展排针，固件全开源并配套分步图文与一键烧录指南"],
        ["痛点：续航短与功耗高（24次）", "Wi-Fi 常连/高刷大屏下仅 1–7 小时续航，部分开源穿戴方案需频繁充电", "软件采用工作/待机/30s 自动休眠三模式策略（待机 ≤8mA），配 400mAh 电池续航约 10 小时"],
        ["痛点：外壳/结构防护差（22次）", "大量淘宝/知乎套件为裸板或亚克力螺丝拼接壳，抗摔防水差、组装易压坏排线", "设计上下卡扣式一体阻燃 ABS 外壳，内置防水硅胶垫圈与防尘网，实现生活防水与免螺丝快拆"],
        ["需求：极致便携轻量（17次）", "主流开发套件偏大偏厚（如桌面教学板或 950mAh 大表壳），不适合口袋/随身携带", "双层 PCB 压缩至 52×35mm，整机尺寸严格控制在 55×38×12mm、重量约 42g（≤45g）"],
        ["痛点：识别与降噪精度低（7次）", "嘈杂环境单麦拾音不准、无矢量加速导致边缘唤醒/图像预处理延迟与卡顿", "驻极体麦克风搭配硬件降噪电路，利用 ESP32-S3 矢量 ML 指令集加速本地语音唤醒与特征提取"],
        ["痛点：发热与散热不良（5次）", "高负载音频/无线/相机并发或紧凑堆叠时主板温升明显，影响稳定性", "射频与传感分区布线隔离，主控芯片贴合微型导热垫片并预留内部散热间隙被动散热"],
    ]
    fill_table_body(t[4], t4_rows, font_size=8.8)

    # 9. 4.3 表5 核心元器件选型清单 (T5)
    t5_rows = [
        ["主控", "ESP32-S3-WROOM-1", "双核 LX7 240MHz，Wi-Fi4 + BLE5.0，矢量 ML 指令集（乐鑫官网核验）", "16.0"],
        ["语音", "微型驻极体麦克风 + 降噪电路", "高灵敏度（约 4mm×2mm），参考微雪 I2S/降噪音频架构", "2.0"],
        ["图像", "OV2640 微型摄像头", "DVP 接口，最高 720P 轻量化采集，适配边缘图像识别", "8.0"],
        ["温湿度", "SHT30", "精度 ±0.3℃ / ±2%RH，I2C 接口（立创商城核验）", "6.0"],
        ["姿态", "MPU6050", "九轴/六轴姿态传感，I2C 接口，运动/手势感知", "5.0"],
        ["显示", "0.96 寸 TFT SPI 屏", "160×128 / 160×80 分辨率，低功耗 SPI 接口（参考微雪模块）", "8.0"],
        ["电源", "3.7V 400mAh 超薄锂电 + TP4056", "Type-C 充电，过充/过压/过流保护，支持休眠节能", "6.0"],
        ["结构", "ABS 一体卡扣外壳 + 硅胶件", "阻燃 ABS、生活防水硅胶垫圈、防滑底垫与防尘网", "4.0"],
        ["合计", "均衡全能优选方案（共 8 大模块）", "与 ABM 方案二硬件 BOM 成本测算严格一致", "55.0"],
    ]
    fill_table_body(t[5], t5_rows, font_size=8.8)

    # 10. 五、5.1 表6 智能体行为规则与参数依据 (T6)
    t6_rows = [
        ["竞品智能体\n(CompetitorAgent)", "读取市场现有竞品价格中位数与目标锚点（¥99），模拟竞品调价/促销波动，输出各方案的价格竞争压力修正项", "对应 4.1 竞品对比（表3，ESP32-S3 有价格竞品中位数与三档价位区间）"],
        ["消费者智能体\n(ConsumerAgent)", "500 个异质性主体按学生(30%)、创客(30%)、物联网开发者(20%)、硬件爱好者(20%)分配权重并叠加 ±10% 个体偏置，对三方案综合打分", "对应 4.2 痛点词频分析（表4，开源/续航/外壳/便携高频痛点及四类目标群体）"],
        ["供应链智能体\n(SupplyChainAgent)", "依据 BOM 复杂程度与器件通用性生成每轮供货波动与量产良率扰动（方案三高端大屏/多传感波动 ±5%，方案二稳定 ±1.5%）", "对应 4.3 元器件选型（表5 BOM 成本与立创/微雪供货成熟度）"],
        ["技术稳定性智能体\n(TechStabilityAgent)", "根据热风险、算力瓶颈与功耗预算输出运行时体验修正（散热风险越大、无降噪/无矢量加速则扣除相应稳定性分值）", "对应 4.1–4.2 技术与知乎发热/识别率/续航痛点调研"],
    ]
    fill_table_body(t[6], t6_rows, font_size=8.8)

    # 11. 5.2 表7 评价指标与权重 (T7)
    t7_rows = [
        ["成本", "20%", "对应学生与创客群体的价格敏感度（表3中低价套件走量显著，99元以下扩散最快）"],
        ["便携性", "25%", "对应知乎/淘宝“体积偏厚重、裸板无壳”的高频吐槽（外壳/结构22次+体积17次）"],
        ["功耗续航", "25%", "对应“单次续航不足8小时”痛点（续航/功耗24次），直接决定随身可用性"],
        ["功能实用性", "20%", "对应多模态语音+视觉+传感+开源二次开发核心诉求（开源/扩展性32次）"],
        ["量产可行性", "10%", "对应供应链供货稳定性、注塑开模良率与成本波动风险"],
    ]
    fill_table_body(t[7], t7_rows, font_size=9.0)

    # 12. 5.3 仿真设置与得分分布 (P059–P061 + 图2)
    p1_stat = abm["plans"]["方案一·入门极简"]
    p2_stat = abm["plans"]["方案二·均衡全能（优选）"]
    p3_stat = abm["plans"]["方案三·高端全功能"]
    replace_paragraph(p[59], f"仿真轮次：{abm['n_rounds']} 轮；消费者智能体数量：{abm['n_consumers']} 个；随机种子：{abm['seed']}。")
    replace_paragraph(p[60], f"在 Mesa 3.5.4 框架下完成 1000 轮蒙特卡洛仿真：方案一均分 {p1_stat['mean_score']}（标准差 {p1_stat['std_score']}，95% 区间 {p1_stat['ci_95']}）；方案二均分 {p2_stat['mean_score']}（标准差 {p2_stat['std_score']}，95% 区间 {p2_stat['ci_95']}）；方案三均分 {p3_stat['mean_score']}（标准差 {p3_stat['std_score']}，95% 区间 {p3_stat['ci_95']}）。")
    replace_paragraph(p[61], "从得分分布直方图与箱线图（图2）可见，方案二不仅均值领先第二名逾 20 分，而且方差最小（0.359），在竞品调价、供应链波动与热稳定性扰动下表现最为稳健。")
    insert_image_after(p[61], OUTPUTS_DIR / "fig2_abm_score_distribution.png", "图2  1000轮蒙特卡洛仿真得分分布直方图与箱线图", width_inches=6.0)

    # 13. 六、表8 三套设计方案 ABM 推演结果对比 (T8) & 图3 & 拓展图4
    t8_rows = [
        ["主控芯片", "ESP32 基础版", "ESP32-S3-WROOM-1", "ESP32-S3 高端模组(16M+8M)"],
        ["感知配置", "单麦克风 + 基础温湿度", "降噪麦 + OV2640 + SHT30 + MPU6050", "双麦阵列 + 高清摄像头 + 多传感冗余"],
        ["显示与交互", "无屏幕 / 极简按键", "0.96寸 TFT SPI 屏 + 2 物理按键", "1.3寸大屏 + 快充 + 主动散热"],
        ["硬件 BOM 成本", "28.0 元", "55.0 元（与表5严格一致）", "95.0 元"],
        ["目标售价", "49.0 元", "99.0 元", "189.0 元"],
        ["尺寸 / 重量", "64×44×16mm / 54g", "55×38×12mm / 42g", "68×48×18mm / 68g"],
        ["预估续航", "约 6 小时", "约 10 小时（三模式低功耗）", "约 7 小时（大屏与散热增耗）"],
        ["ABM 仿真均分", f"{p1_stat['mean_score']} 分 (SD={p1_stat['std_score']})", f"{p2_stat['mean_score']} 分 (SD={p2_stat['std_score']})", f"{p3_stat['mean_score']} 分 (SD={p3_stat['std_score']})"],
        ["推演结论", p1_stat["conclusion"], p2_stat["conclusion"], p3_stat["conclusion"]],
    ]
    fill_table_body(t[8], t8_rows, font_size=8.5)

    sens = abm["sensitivity_screen_upgrade"]
    replace_paragraph(p[67], f"择优结论：结合雷达图（图3）各维度面积与稳定性统计，选定“方案二·均衡全能方案”作为最终落地产品规划。该方案硬件 BOM 仅 55 元、定价 99 元精准卡位中端大众区间，兼具 55×38×12mm / 42g 便携体格与 10 小时续航，全面击中 4.1 调研发现的用户核心痛点。")
    replace_paragraph(p[68], f"创新拓展（屏幕尺寸参数敏感性推演）：将方案二的 0.96 寸屏升级为 1.54 寸屏后（BOM 成本 +{sens['delta_bom_rmb']:.0f} 元至 62 元，重量 +{sens['delta_weight_g']:.0f}g 至 48g，续航 {sens['delta_battery_hours']:.1f}h 至 8.5h），重新运行 1000 轮 ABM 仿真，均分由 {sens['baseline_096_mean']} 分降至 {sens['variant_154_mean']} 分（{sens['delta_score']:+.2f} 分，见图4），量化证实 0.96 寸屏在便携随身场景下具有不可替代的性价比优势。")
    insert_image_after(p[68], OUTPUTS_DIR / "fig4_sensitivity_screen_size.png", "图4  拓展敏感性分析：0.96寸屏与1.54寸屏变体ABM得分对比（1000轮）", width_inches=5.4)
    insert_image_after(p[68], OUTPUTS_DIR / "fig3_plan_radar.png", "图3  三套产品设计方案五维能力对比雷达图", width_inches=5.2)

    # 14. 七、软硬件与结构外观设计指南
    # 7.1 硬件设计指南 (P072–P076)
    replace_paragraph(p[72], "1. 总体硬件架构：采用“ESP32-S3 主控 + 多模态感知模块 + 低功耗电源管理 + 交互显示模块 + 开放扩展接口”五层模块化架构，PCB 控制在 52×35mm 双层板规格，控制整机尺寸 55×38×12mm、整机重量 ≤45g（目标 42g）。")
    replace_paragraph(p[73], "2. 核心元器件与接口分配（与表5一致）：主控采用 ESP32-S3-WROOM-1（双核 LX7 240MHz，内置 Wi-Fi4 与 BLE5.0，支持矢量 ML 加速）；DVP 接口接 OV2640（720P 轻量化视觉采集）；I2S/ADC 接高灵敏度驻极体麦克风与降噪前端；I2C 总线并联 SHT30（±0.3℃/±2%RH）与 MPU6050 九轴姿态传感器；SPI 接口驱动 0.96 寸 TFT 显示屏。")
    replace_paragraph(p[74], "3. 电源与低功耗指标：采用 3.7V 400mAh 超薄柔性锂电池配合 TP4056 充电管理芯片与 Type-C 接口，集成过充/过压/过流保护；优化外设电源门控与深度休眠策略，要求待机功耗 ≤8mA、工作平均功耗 ≤45mA，单次充满电续航约 10 小时。")
    replace_paragraph(p[75], "4. PCB 布局与散热规范：严格执行“射频与模拟/传感分区隔离”原则，天线净空区避开电池与金属器件；主控芯片背面贴合微型导热垫片进行被动散热，内部预留热对流间隙，消除连续语音/图像并发时的发热降频隐患。")
    replace_paragraph(p[76], "5. 开源拓展接口设计：板边预留标准 2.54mm 通用 GPIO、I2C 与 SPI 扩展焊盘/排针位及防反接标识，直接响应淘宝与知乎创客用户“二次开发与传感器兼容”的核心诉求。")

    # 7.2 软件设计指南 (P078–P082)
    replace_paragraph(p[78], "1. 分层软件架构：基于 FreeRTOS 实时操作系统构建“底层驱动层（HAL）— 数据处理层 — 算法应用层 — 交互输出层”四层解耦架构，利用 ESP32-S3 双核独立调度无线协议栈与多模态实时任务，保障系统响应延迟 <50ms。")
    replace_paragraph(p[79], "2. 多模态数据同步与预处理：建立 I2C 传感器周期采集任务（MPU6050 100Hz 姿态融合 + SHT30 环境周期采样，卡尔曼滤波去噪）、I2S 音频流降噪缓冲与 OV2640 抽帧采集任务，避免 SPI/I2C 总线竞争卡顿。")
    replace_paragraph(p[80], "3. 端云协同与本地矢量加速：利用 ESP32-S3 矢量 ML 扩展指令集在端侧运行轻量化语音唤醒（ESP-SR）与基础图像特征提取，复杂多模态语义推理通过 Wi-Fi/WebSocket 协同云端大模型（如小智/DeepSeek 接口），兼顾低延迟与本地隐私。")
    replace_paragraph(p[81], "4. 三模式智能低功耗管理：实现“工作模式（全功能开启）— 浅度待机（屏幕息屏/定时采样）— 深度睡眠（无操作 30 秒自动休眠，按键或语音中断唤醒）”三级状态机切换，确保达成约 10 小时的随身续航目标。")
    replace_paragraph(p[82], "5. 开源固件与新手引导体系：全部固件采用开源协议托管，提供清晰的功能自定义 API；针对淘宝差评集中吐槽的“文档难懂”痛点，配套提供网页端一键烧录工具、彩色引脚接线图与分步快速入门视频指南。")

    # 7.3 结构与外观设计指南 (P084–P088)
    replace_paragraph(p[84], "1. 整机结构尺寸与轻量化：结合设计学人机工效尺度，整机尺寸严格定型为 55×38×12mm（掌心可握、轻松放入口袋），整机质量 ≤45g（目标 42g），彻底解决创客 DIY 套件裸露飞线与桌面盒体臃肿问题。")
    replace_paragraph(p[85], "2. 一体化快拆卡扣壳体：摒弃传统淘宝散件常见的亚克力+螺丝拼接方案，采用上下精密卡扣式一体注塑阻燃 ABS 外壳，无外露螺丝，既保证结构刚度又支持学生/创客免工具开盖检修与二次改造。")
    replace_paragraph(p[86], "3. 防护、开孔与内部缓冲：壳体合模处内置防水硅胶密封圈实现生活级防水；屏幕、摄像头、麦克风、Type-C 与双物理按键精准定位并对孔缘做防刮倒角；麦克风与摄像头开孔内置微孔防尘网；内部预留电池缓冲泡棉腔体与主控导热间隙。")
    replace_paragraph(p[87], "4. 外观造型与 CMF 规范：确立极简科技美学风格，机身采用细腻哑光磨砂表面处理（防指纹、防滑耐磨），提供深空灰与皓月白两款中性纯色方案；四边采用大圆弧倒角过渡（无尖锐棱角），提升长时间手持与儿童/学生群体使用安全性。")
    replace_paragraph(p[88], "5. 正面视觉布局与便携细节：正面遵循对称均衡构图——居中嵌装 0.96 寸屏幕，上方对称布置摄像头与降噪拾音孔，下方设置两颗微凸实体按键实现盲操；机身底部贴合防滑硅胶垫片，侧面预留隐藏式挂绳孔并丝印极简型号与接口参数。")

    # 15. 八、实验心得与分工说明 (P091–P096)
    replace_paragraph(p[91], "【成员分工】本实验由林嘉蕙（学号 24S039055）独立完成：负责 Python 3.13 虚拟环境搭建、合规爬虫与 Selenium 动态采集脚本开发、淘宝/京东/知乎多源样本采集、jieba 清洗与痛点统计、Mesa ABM 多智能体建模及设计指南与报告撰写。")
    replace_paragraph(p[92], "【问题与解决 1：环境兼容性与 TLS 连接中断】初期测试发现本机默认 Python 3.15.2 尚未适配部分科学计算库，遂切换至 Python 3.13.0 构建独立 venv；在批量请求 GitHub API 与微雪网站时偶发 SSLEOFError，通过在 common.py 引入带重试策略的 requests.Session 与短连接头成功稳定抓取。")
    replace_paragraph(p[93], "【问题与解决 2：动态渲染价格提取与购物车误匹配】静态 requests 无法抓取微雪电子 JS 异步加载的产品价格，改用 Selenium 4.54.0 驱动 Edge 显式等待后成功取到页面文本；初期正则误匹配了页面顶部购物车的“¥0”，经定位价格 DOM 标签与优先匹配“价格 ¥xx”规则后成功修正为真实售价。")
    replace_paragraph(p[94], "【问题与解决 3：电商关键词漂移与合规边界处理】淘宝在长关键词“nRF52840 核心 便携 智能 设备”下触发模糊拆词导致召回图书等无关项，通过在清洗阶段新增芯片校验过滤掉 5 条噪声，并由京东同词检索及微雪/知乎样本实现交叉补全；对 robots.txt 禁止或遇“访问异常提示”的页面均坚持合规中止，不越权绕过。")
    replace_paragraph(p[95], "【问题与解决 4：Mesa 3.5.4 API 迁移与敏感性定量验证】指导书代码骨架基于早期 Mesa 版本，实际安装的 Mesa 3.5.4 中 Agent.__init__ 已取消位置参数 unique_id 且推荐使用 rng 参数，通过查阅签名完成适配并稳定跑通 1000 轮蒙特卡洛推演与 0.96 寸/1.54 寸屏敏感性对比。")
    replace_paragraph(p[96], "【综合体会】将“数据爬虫 + 痛点分词 + ABM 多智能体仿真”前置到硬件选型与工业外观设计之前，使 55×38×12mm 尺寸、42g 重量、99 元定价与 ABS 卡扣壳体等设计决策都有了可复现的数据支撑，深刻体会到数据驱动产品规划在 AIoT 软硬件协同设计中的价值。")

    # 16. 九、参考文献与数据来源 (P099–P102)
    replace_paragraph(p[99], "[1] 乐鑫信息科技 (Espressif). ESP32-S3 Wi-Fi & BLE 5 SoC 产品技术规格与官方新闻室[EB/OL]. https://www.espressif.com/zh-hans/products/socs/esp32-s3 及 https://www.espressif.com/zh-hans/company/newsroom/news, 采集时间: 2026-11-27.")
    replace_paragraph(p[100], "[2] 微雪电子 (Waveshare). ESP32-S3 / ESP32 / STM32F4 / nRF52840 / RP2040 开发套件与传感器模块公开参数[EB/OL]. https://www.waveshare.net/left_column/ESP32-Board-Kit.htm, 采集时间: 2026-11-27.")
    replace_paragraph(p[101], "[3] 淘宝网 & 京东商城. 随身智能硬件五类主控芯片公开商品检索与详情页数据（含幻尔小智、征辰小智、泽杰ESP32-S3、STM32、nRF52840-Dongle、RP2040 Pico等）[EB/OL]. https://s.taobao.com/search 与 https://search.jd.com/, 采集时间: 2026-11-27.")
    replace_paragraph(p[102], "[4] 知乎专栏与问答社区 & 电子行业资讯平台（21IC电子网、与非网 Eefocus、GitHub 开源社区、立创商城）. 20款便携智能硬件开源与消费评测及BOM器件参考[EB/OL]. https://www.zhihu.com/search 与 https://www.szlcsc.com/, 采集时间: 2026-11-27.")

    # 17. 删除全部灰色斜体提示文字、填写说明与示例行（从后往前删避免索引偏移）
    hint_indices = [3, 7, 13, 18, 22, 27, 33, 36, 41, 45, 50, 54, 58, 63, 66, 70, 90, 98]
    for idx in sorted(hint_indices, reverse=True):
        remove_paragraph(p[idx])

    doc.save(str(OUTPUT_DOCX_PATH))
    print(f"成功生成完整实验报告: {OUTPUT_DOCX_PATH}")


if __name__ == "__main__":
    main()
