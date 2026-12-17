"""Benchmark metrics (CER / RTF), corpus loader, and CSV/HTML report generator."""
from __future__ import annotations

import base64
import csv
import html
import io
import json
import re
import statistics
import time
from collections import defaultdict
from pathlib import Path


_PUNCT_RE = re.compile(r"[\s\.,!?;:\"'`~@#\$%\^&\*\(\)\-_=\+\[\]\{\}\\/\|<>，。！？；：“”‘’（）【】《》、·—…]+")


def normalize_for_cer(text: str) -> str:
    return _PUNCT_RE.sub("", text).lower()


def _edit_distance(a: list[str], b: list[str]) -> int:
    n, m = len(a), len(b)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[m]


def compute_cer(ref: str, hyp: str, lang: str = "zh") -> float:
    """Chinese character error rate or English word error rate after punctuation normalization."""
    if lang == "en":
        r = [w for w in re.sub(r"[^\w\s]", "", ref.lower()).split() if w]
        h = [w for w in re.sub(r"[^\w\s]", "", hyp.lower()).split() if w]
    else:
        r = list(normalize_for_cer(ref))
        h = list(normalize_for_cer(hyp))
    if not r:
        return 0.0 if not h else 1.0
    return round(_edit_distance(r, h) / len(r), 4)


def load_corpus(corpus_dir: Path) -> list[dict]:
    meta_path = corpus_dir / "corpus.json"
    if not meta_path.exists():
        return []
    return json.loads(meta_path.read_text(encoding="utf-8"))


def aggregate_runs(runs: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in runs:
        groups[(r["platform"], r["device"], r["engine"], r["kind"])].append(r)
    summary = []
    for (platform, device, engine, kind), items in sorted(groups.items()):
        firsts = [x["first_ms"] for x in items]
        totals = [x["total_ms"] for x in items]
        rtfs = [x["rtf"] for x in items if x["rtf"] is not None]
        cers = [x["cer"] for x in items if x["cer"] is not None]
        bytess = [x["bytes"] for x in items]
        summary.append(
            {
                "platform": platform,
                "device": device,
                "engine": engine,
                "kind": kind,
                "count": len(items),
                "first_ms_mean": round(statistics.mean(firsts), 1),
                "first_ms_median": round(statistics.median(firsts), 1),
                "total_ms_mean": round(statistics.mean(totals), 1),
                "rtf_mean": round(statistics.mean(rtfs), 3) if rtfs else None,
                "cer_mean": round(statistics.mean(cers), 4) if cers else None,
                "bytes_mean": round(statistics.mean(bytess)),
            }
        )
    return summary


def _render_chart_b64(summary: list[dict]) -> str:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        if not summary:
            return ""
        labels = [f"{s['platform']}\n{s['engine']}/{s['kind']}" for s in summary]
        firsts = [s["first_ms_mean"] for s in summary]
        totals = [s["total_ms_mean"] for s in summary]
        fig, ax = plt.subplots(figsize=(9, 4), dpi=150)
        x = range(len(labels))
        w = 0.35
        ax.bar([i - w / 2 for i in x], firsts, width=w, label="首字/首包延迟 first_ms (ms)", color="#2563eb")
        ax.bar([i + w / 2 for i in x], totals, width=w, label="总耗时 total_ms (ms)", color="#10b981")
        for i in x:
            ax.text(i - w / 2, firsts[i] + 15, f"{firsts[i]:.0f}", ha="center", va="bottom", fontsize=8)
            ax.text(i + w / 2, totals[i] + 15, f"{totals[i]:.0f}", ha="center", va="bottom", fontsize=8)
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_ylabel("毫秒 (ms)")
        ax.set_title("Lab 7 端侧与服务器侧 ASR / TTS 对比汇总")
        ax.legend(fontsize=8.5)
        ax.grid(axis="y", linestyle=":", alpha=0.5)
        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def generate_report_files(runs: list[dict], reports_dir: Path) -> dict:
    reports_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    csv_path = reports_dir / f"compare_{ts}.csv"
    html_path = reports_dir / f"compare_{ts}.html"

    fieldnames = [
        "id", "created_at", "platform", "device", "engine", "kind",
        "item_id", "ref_text", "text", "first_ms", "total_ms",
        "audio_ms", "bytes", "cer", "rtf", "notes",
    ]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in runs:
            w.writerow({k: r.get(k, "") for k in fieldnames})

    summary = aggregate_runs(runs)
    chart_b64 = _render_chart_b64(summary)
    chart_html = (
        f'<div style="margin:16px 0;"><img src="data:image/png;base64,{chart_b64}" style="max-width:100%;border:1px solid #e2e8f0;border-radius:8px;"/></div>'
        if chart_b64 else ""
    )

    sum_rows = "".join(
        f"<tr><td>{html.escape(s['platform'])}</td><td>{html.escape(s['device'])}</td>"
        f"<td>{html.escape(s['engine'])}</td><td>{html.escape(s['kind'])}</td>"
        f"<td>{s['count']}</td><td>{s['first_ms_mean']} ({s['first_ms_median']})</td>"
        f"<td>{s['total_ms_mean']}</td><td>{s['rtf_mean'] if s['rtf_mean'] is not None else '—'}</td>"
        f"<td>{s['cer_mean'] if s['cer_mean'] is not None else '—'}</td><td>{s['bytes_mean']}</td></tr>"
        for s in summary
    )
    detail_rows = "".join(
        f"<tr><td>{r['id']}</td><td>{html.escape(r['platform'])}</td><td>{html.escape(r['device'])}</td>"
        f"<td>{html.escape(r['engine'])}</td><td>{html.escape(r['kind'])}</td><td>{html.escape(r['item_id'])}</td>"
        f"<td>{r['first_ms']:.1f}</td><td>{r['total_ms']:.1f}</td><td>{r['audio_ms']:.0f}</td>"
        f"<td>{r['bytes']}</td><td>{r['cer'] if r['cer'] is not None else '—'}</td>"
        f"<td>{r['rtf'] if r['rtf'] is not None else '—'}</td>"
        f"<td>{html.escape(r['text'])}</td><td>{html.escape(r.get('notes',''))}</td></tr>"
        for r in runs
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>Lab 7 端侧与服务器侧 ASR/TTS 对比报告</title>
<style>
body{{font-family:"Microsoft YaHei",sans-serif;max-width:1180px;margin:24px auto;padding:0 16px;color:#0f172a;background:#f8fafc;}}
h1,h2{{color:#1e293b;}} table{{border-collapse:collapse;width:100%;background:#fff;margin:12px 0 24px;font-size:13px;}}
th,td{{border:1px solid #cbd5e1;padding:7px 9px;text-align:left;}} th{{background:#e2e8f0;}}
.meta{{color:#475569;font-size:13px;}}
</style></head><body>
<h1>Lab 7 端侧与服务器侧 ASR/TTS 对比报告</h1>
<p class="meta">生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')} ｜ 样本总数：{len(runs)} ｜ 分组数：{len(summary)}</p>
{chart_html}
<h2>一、分组汇总（均值 / 中位数）</h2>
<table><thead><tr><th>Platform</th><th>Device</th><th>Engine</th><th>Kind</th><th>N</th><th>first_ms 均值(中位数)</th><th>total_ms 均值</th><th>RTF 均值</th><th>CER 均值</th><th>bytes 均值</th></tr></thead>
<tbody>{sum_rows or '<tr><td colspan="10">暂无数据</td></tr>'}</tbody></table>
<h2>二、逐条明细</h2>
<table><thead><tr><th>ID</th><th>Platform</th><th>Device</th><th>Engine</th><th>Kind</th><th>Item</th><th>first_ms</th><th>total_ms</th><th>audio_ms</th><th>bytes</th><th>CER</th><th>RTF</th><th>文本</th><th>备注</th></tr></thead>
<tbody>{detail_rows or '<tr><td colspan="14">暂无数据</td></tr>'}</tbody></table>
</body></html>"""
    html_path.write_text(html_doc, encoding="utf-8")

    return {
        "ok": True,
        "count": len(runs),
        "summary": summary,
        "csv_path": str(csv_path.resolve()),
        "html_path": str(html_path.resolve()),
        "csv_rel": f"reports/{csv_path.name}",
        "html_rel": f"reports/{html_path.name}",
    }
