#!/usr/bin/env python3
"""PC simulator client (tools/app_sim.py) to verify all 4 Lab 7 workflows & benchmark corpus."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import aiohttp
import websockets

ROOT = Path(__file__).resolve().parents[1]


async def sim_workflows(base: str) -> None:
    ws_url = base.replace("http://", "ws://") + "/ws/asr"
    wav_path = ROOT / "corpus" / "zh-01.wav"
    async with aiohttp.ClientSession() as sess:
        # 1) Streaming WS ASR -> Meeting summarize -> list meetings
        if wav_path.exists():
            with wave.open(str(wav_path), "rb") as wf:
                pcm = wf.readframes(wf.getnframes())
            async with websockets.connect(ws_url) as ws:
                await ws.send(json.dumps({"type": "start", "sample_rate": 16000}))
                await ws.recv()
                t0 = time.perf_counter()
                first_ms = None
                for i in range(0, len(pcm), 640):
                    await ws.send(pcm[i : i + 640])
                    await asyncio.sleep(0.01)
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.001)
                        ev = json.loads(raw)
                        if ev.get("type") in ("partial", "segment") and ev.get("text") and first_ms is None:
                            first_ms = round((time.perf_counter() - t0) * 1000, 1)
                    except asyncio.TimeoutError:
                        pass
                await ws.send(json.dumps({"type": "stop"}))
                final = None
                while True:
                    ev = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                    if ev.get("type") == "final":
                        final = ev
                        break
                print(f"[1/4 会议转写 WS] text={final['text']!r} ms={final['ms']} bytes={final['bytes']}")
                transcript = final["text"] or "今天主要讨论语音识别和语音合成的跨平台联调方案。"
        else:
            transcript = "今天主要讨论语音识别和语音合成的跨平台联调方案。"

        async with sess.post(
            f"{base}/api/meeting/summarize",
            json={"title": "跨平台联调会议", "transcript": transcript, "asr_engine": "server", "duration_ms": 4800},
        ) as r:
            m = await r.json()
            print(f"[1/4 会议纪要] id={m['id']} degraded={m['degraded']} summary={m['summary']}")

        # 2) Translate + TTS
        async with sess.post(f"{base}/api/translate", json={"text": "今天我们完成了 Flutter 跨平台语音助手实验。", "asr_engine": "server"}) as r:
            tr = await r.json()
            print(f"[2/4 翻译] {tr['source_lang']}->{tr['target_lang']}: {tr['target_text']}")
        async with sess.post(f"{base}/api/tts", json={"text": "今天我们完成了跨平台语音助手实验。"}) as r:
            tts_pcm = await r.read()
            print(f"[2/4 TTS朗读] bytes={len(tts_pcm)} first={r.headers.get('X-TTS-First-Ms')}ms rtf={r.headers.get('X-RTF')}")

        # 3) Lifelog + stats
        async with sess.post(f"{base}/api/lifelog/parse", json={"text": "晚上在实验室完成了端侧与服务器侧ASR对比测试，很有成就感！", "asr_engine": "server"}) as r:
            ll = await r.json()
            print(f"[3/4 生活记录] id={ll['id']} category={ll['category']} tags={ll['tags']} mood={ll['mood']}")
        async with sess.get(f"{base}/api/lifelogs/stats") as r:
            st = await r.json()
            print(f"[3/4 分类统计] {st['stats']}")

        # 4) Bench corpus ASR & TTS
        await run_corpus_bench(sess, base)


async def run_corpus_bench(sess: aiohttp.ClientSession, base: str) -> None:
    async with sess.get(f"{base}/api/bench/corpus") as r:
        corpus = (await r.json()).get("items", [])
    print(f"\n[4/4 对比语料基准测试] 共 {len(corpus)} 条语料...")
    for item in corpus:
        iid = item["id"]
        async with sess.get(f"{base}/api/bench/corpus/{iid}.wav") as wr:
            wav_bytes = await wr.read()
        t0 = time.perf_counter()
        async with sess.post(f"{base}/api/asr?format=wav", data=wav_bytes) as ar:
            ares = await ar.json()
        total_ms = round((time.perf_counter() - t0) * 1000, 1)
        async with sess.post(
            f"{base}/api/bench/submit",
            json={
                "device": "pc-app_sim",
                "platform": "windows",
                "engine": "server",
                "kind": "asr",
                "item_id": iid,
                "ref_text": item["text"],
                "text": ares["text"],
                "first_ms": ares["ms"],
                "total_ms": total_ms,
                "audio_ms": ares["audio_ms"],
                "bytes": len(wav_bytes),
                "notes": "app_sim 语料基线",
            },
        ) as sr:
            sres = await sr.json()
        print(f"  ASR {iid}: first={ares['ms']}ms total={total_ms}ms cer={sres['cer']} rtf={sres['rtf']} hyp={ares['text']!r}")

    for item in corpus[:3]:
        iid = item["id"]
        t0 = time.perf_counter()
        async with sess.post(f"{base}/api/tts", json={"text": item["text"]}) as tr:
            pcm = await tr.read()
            first_ms = float(tr.headers.get("X-TTS-First-Ms", 0))
            audio_ms = float(tr.headers.get("X-Audio-Ms", 0))
        total_ms = round((time.perf_counter() - t0) * 1000, 1)
        async with sess.post(
            f"{base}/api/bench/submit",
            json={
                "device": "pc-app_sim",
                "platform": "windows",
                "engine": "server",
                "kind": "tts",
                "item_id": iid,
                "ref_text": item["text"],
                "text": item["text"],
                "first_ms": first_ms,
                "total_ms": total_ms,
                "audio_ms": audio_ms,
                "bytes": len(pcm),
                "notes": "Piper 语料基线",
            },
        ) as sr:
            sres = await sr.json()
        print(f"  TTS {iid}: first={first_ms}ms total={total_ms}ms audio={audio_ms}ms rtf={sres['rtf']} bytes={len(pcm)}")

    async with sess.get(f"{base}/api/bench/report") as rr:
        rep = await rr.json()
    print(f"\n[报告已导出] CSV={rep['csv_rel']} | HTML={rep['html_rel']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8776")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--bench-only", action="store_true")
    args = ap.parse_args()

    if args.bench_only:
        async def _b():
            async with aiohttp.ClientSession() as sess:
                await run_corpus_bench(sess, args.base)
        asyncio.run(_b())
    else:
        asyncio.run(sim_workflows(args.base))


if __name__ == "__main__":
    main()
