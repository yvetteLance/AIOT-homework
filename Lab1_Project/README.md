# Lab 1 - 4.1 数据采集与清洗脚手架

## 目录结构
- `venv/`：Python 3.13 独立虚拟环境
- `scripts/common.py`：合规爬取（`robots.txt` 校验、>=1.5s 限速、登录/验证码自动跳过）与隐私脱敏工具
- `scripts/crawl_sources.py`：四类数据源小批量试抓与合规性探测脚本
- `scripts/clean_and_analyze.py`：数据去重、清洗、`jieba` 痛点分词统计与图 1 绘制脚本
- `data/raw/`：爬虫抓回的原始未清洗数据（用于实验报告 3.3 附录）
- `data/manual_templates/`：需登录电商/社交平台的人工浏览录入 CSV 模板
- `data/processed/`：清洗后的标准竞品表、痛点汇总与数据质量报告
- `outputs/`：生成的实验报告插图（如 `fig1_competitor_analysis.png`）

## 运行顺序
```powershell
.\venv\Scripts\activate
python scripts\crawl_sources.py
python scripts\clean_and_analyze.py
```
