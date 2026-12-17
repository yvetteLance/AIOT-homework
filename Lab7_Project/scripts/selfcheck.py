#!/usr/bin/env python3
"""Lab 7 verification suite: B1~B10 assertions (mock or --real)."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import aiohttp
import numpy as np
import websockets

ROOT = Path(__file__).resolve().parents[1]
BASE_DEFAULT = "http://127.0.0.1:8776"


def make_sine_wav_bytes(dur_s: float = 1.2) -> bytes:
    import io
    n = int(16000 * dur_s)
    t = np.arange(n) / 16000.0
    pcm = (0.25 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000); wf.writeframes(pcm)
    return buf.getvalue()


async def run_checks(base: str, wav_path: Path | None) -> None:
    ws_url = base.replace("http://", "ws://").replace("https://", "wss://") + "/ws/asr"
    wav_bytes = wav_path.read_bytes() if (wav_path and wav_path.exists()) else make_sine_wav_bytes()

    async with aiohttp.ClientSession() as sess:
        # B1: /api/health
        async with sess.get(f"{base}/api/health") as r:
            assert r.status == 200, f"B1 status {r.status}"
            h = await r.json()
            assert h.get("ok") and "asr_engine" in h and "device_port" in h, f"B1 bad body: {h}"
            print(f"[PASS] B1 /api/health: mode={h['mode']}, asr={h['asr_engine']}, tts={h['tts_engine']}, device_port={h['device_port']}")

        # B2: /api/asr
        async with sess.post(f"{base}/api/asr?format=wav", data=wav_bytes) as r:
            assert r.status == 200, f"B2 status {r.status}"
            a = await r.json()
            for k in ("text", "ms", "audio_ms", "rtf", "bytes"):
                assert k in a, f"B2 missing {k}: {a}"
            print(f"[PASS] B2 /api/asr: text={a['text']!r}, ms={a['ms']}, audio_ms={a['audio_ms']}, rtf={a['rtf']}")

        # B3: WS /ws/asr
        import io
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
        ws_evs = []
        async with websockets.connect(ws_url) as ws:
            await ws.send(json.dumps({"type": "start", "sample_rate": 16000}))
            ready = json.loads(await ws.recv())
            assert ready.get("type") == "ready", f"B3 expected ready, got {ready}"
            ws_evs.append("ready")
            for i in range(0, len(pcm), 640):
                await ws.send(pcm[i : i + 640])
                await asyncio.sleep(0.005)
            await ws.send(json.dumps({"type": "stop"}))
            final_ev = None
            while True:
                ev = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                ws_evs.append(ev.get("type"))
                if ev.get("type") == "final":
                    final_ev = ev
                    break
            assert final_ev and "text" in final_ev and "ms" in final_ev
            print(f"[PASS] B3 WS /ws/asr: seq={ws_evs}, text={final_ev['text']!r}, ms={final_ev['ms']}")

        # B4: /api/tts
        async with sess.post(f"{base}/api/tts", json={"text": "今天天气不错，语音合成测试。"}) as r:
            assert r.status == 200, f"B4 status {r.status}"
            body = await r.read()
            for hdr in ("X-TTS-First-Ms", "X-TTS-Ms", "X-Audio-Ms", "X-RTF", "X-Engine"):
                assert hdr in r.headers, f"B4 missing header {hdr}"
            assert len(body) > 1000, f"B4 empty audio {len(body)}"
            print(f"[PASS] B4 /api/tts: bytes={len(body)}, first={r.headers['X-TTS-First-Ms']}ms, rtf={r.headers['X-RTF']}")

        # B5: /api/meeting/summarize + /api/meetings
        async with sess.post(
            f"{base}/api/meeting/summarize",
            json={"title": "Lab7联调例会", "transcript": "今天讨论语音识别与跨平台APP联调，决定周五前完成对比测试。", "asr_engine": "server"},
        ) as r:
            assert r.status == 200
            m = await r.json()
            for k in ("id", "summary", "decisions", "actions", "keywords", "degraded"):
                assert k in m
        async with sess.get(f"{base}/api/meetings") as r:
            assert r.status == 200
            ml = await r.json()
            assert any(x["id"] == m["id"] for x in ml["items"]), "B5 not persisted in meetings"
            print(f"[PASS] B5 会议纪要与落库: id={m['id']}, degraded={m['degraded']}, count={ml['count']}")

        # B6: /api/translate (zh->en and en->zh)
        async with sess.post(f"{base}/api/translate", json={"text": "我们需要测试端侧与服务器侧的语音识别延迟。"}) as r1:
            t1 = await r1.json()
            assert r1.status == 200 and t1["source_lang"] == "zh" and t1["target_lang"] == "en" and t1["target_text"]
        async with sess.post(f"{base}/api/translate", json={"text": "Cross platform voice assistant test completed."}) as r2:
            t2 = await r2.json()
            assert r2.status == 200 and t2["source_lang"] == "en" and t2["target_lang"] == "zh" and t2["target_text"]
        print(f"[PASS] B6 双语检测与互译: zh->en={t1['target_text'][:36]!r} | en->zh={t2['target_text'][:36]!r}")

        # B7: /api/lifelog/parse + category enum + tags list
        allowed = {"工作", "学习", "健康", "家庭", "财务", "旅行", "其他"}
        async with sess.post(f"{base}/api/lifelog/parse", json={"text": "今晚在操场跑了五公里，明天早起继续复习AIOT实验。"}) as r:
            assert r.status == 200
            ll = await r.json()
            assert ll["category"] in allowed and isinstance(ll["tags"], list), f"B7 bad: {ll}"
            print(f"[PASS] B7 生活记录结构化: category={ll['category']}, tags={ll['tags']}")

        # B8: /api/bench/submit CER + /api/bench/report CSV/HTML
        async with sess.post(
            f"{base}/api/bench/submit",
            json={
                "device": "selfcheck", "platform": "windows", "engine": "server", "kind": "asr",
                "item_id": "zh-01", "ref_text": "今天开会", "text": "今天凯会",
                "first_ms": 200, "total_ms": 400, "audio_ms": 2000, "bytes": 64000,
            },
        ) as r:
            assert r.status == 200
            sub = await r.json()
            assert abs(sub["cer"] - 0.25) < 1e-3 and abs(sub["rtf"] - 0.2) < 1e-3, f"B8 bad cer/rtf: {sub}"
        async with sess.get(f"{base}/api/bench/report") as r:
            assert r.status == 200
            rep = await r.json()
            assert Path(rep["csv_path"]).exists() and Path(rep["html_path"]).exists()
            print(f"[PASS] B8 对比与报告: cer={sub['cer']}, rtf={sub['rtf']}, html={rep['html_rel']}")

        # B9: invalid requests -> 400 / 404 uniform error body {"error", "code"}
        async with sess.post(f"{base}/api/translate", json={"text": "你好", "target": "fr"}) as r_bad:
            eb = await r_bad.json()
            assert r_bad.status == 400 and "error" in eb and eb.get("code") == 400, f"B9 400 bad: {eb}"
        async with sess.get(f"{base}/api/does-not-exist") as r_404:
            e4 = await r_404.json()
            assert r_404.status == 404 and "error" in e4 and e4.get("code") == 404, f"B9 404 bad: {e4}"
        print("[PASS] B9 异常请求与统一错误体: 400 + 404 符合 {error, code}")

        # B10: /api/device/say with 0 devices connected
        async with sess.post(f"{base}/api/device/say", json={"text": "测试联动"}) as r:
            assert r.status == 200
            d10 = await r.json()
            assert d10.get("delivered") == 0, f"B10 expected delivered=0, got {d10}"
            print(f"[PASS] B10 ESP32 联动接口: 无在线设备时 delivered={d10['delivered']}")

    print("\n自检结果: B1~B10 全部通过")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE_DEFAULT)
    ap.add_argument("--real", action="store_true", help="Attach to running real server instead of spawning mock")
    args = ap.parse_args()

    wav = ROOT / "corpus" / "zh-01.wav"
    if args.real:
        asyncio.run(run_checks(args.base, wav))
        return

    with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as tf:
        log_path = Path(tf.name)
    proc = subprocess.Popen(
        [sys.executable, "-u", "server/main.py", "--mock", "--device-port", "8785", "--app-port", "8786", "--log-file", str(log_path)],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        t0 = time.time()
        while time.time() - t0 < 20:
            try:
                import urllib.request
                with urllib.request.urlopen("http://127.0.0.1:8786/api/health", timeout=2) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.3)
        asyncio.run(run_checks("http://127.0.0.1:8786", wav))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        try:
            log_path.unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    main()
