#!/usr/bin/env python3
"""PC 端模拟客户端：代替 ESP32 跑通「上行麦克风 -> 网关 -> TTS 下行」链路。

示例：
  python tools/client_sim.py --text "你好"                       # 纯文本，验证 LLM/TTS
  python tools/client_sim.py --wav test.wav                      # 模拟连续麦克风
  python tools/client_sim.py --wav test.wav --abort              # 播报中发 abort，验证打断
  python tools/client_sim.py --text "看看这是什么" --auto-image a.jpg   # 自动响应 capture
  python tools/client_sim.py --text "你好" --playback-done --json-log ev.json
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import websockets

FRAME_MS = 20
RATE = 16000
FRAME_BYTES = int(RATE * FRAME_MS / 1000) * 2  # 16 bit 单声道
PROTOCOL_VERSION = "1.1"


def load_wav_16k(path: str) -> bytes:
    import soundfile as sf

    data, rate = sf.read(path, dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if rate != RATE:
        from math import gcd

        from scipy.signal import resample_poly

        g = gcd(RATE, rate)
        data = resample_poly(data, RATE // g, rate // g)
    return (np.clip(data, -1, 1) * 32767).astype(np.int16).tobytes()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8765")
    ap.add_argument("--wav", help="16 kHz 单声道 wav；省略则用 --text")
    ap.add_argument("--text", help="直接发送文本，跳过 ASR")
    ap.add_argument("--image", help="发送一张 JPEG 作为多模态输入")
    ap.add_argument("--auto-image", help="收到网关 capture 时自动回这张 JPEG")
    ap.add_argument("--abort", action="store_true", help="收到首包 TTS 后发 abort，验证打断")
    ap.add_argument("--barge", action="store_true", help="--abort 的兼容别名")
    ap.add_argument("--playback-done", action="store_true", help="收到 tts_end 后上报 playback_done")
    ap.add_argument("--json-log", help="把事件序列写入该 JSON 文件")
    ap.add_argument("--device-id", default="pc-sim", help="hello.deviceId")
    ap.add_argument("--version", default=PROTOCOL_VERSION, help="hello.version")
    ap.add_argument("--fast", action="store_true", help="不按实时节奏推流")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--out", default="tools/received.pcm")
    args = ap.parse_args()

    want_abort = args.abort or args.barge
    audio_out = bytearray()
    events: list[dict] = []
    speaking_started = False
    abort_task: asyncio.Task | None = None
    stream_done = asyncio.Event()
    done = asyncio.Event()
    t0 = time.time()

    def log(*a):
        print(f"[{time.time() - t0:6.2f}s]", *a, flush=True)

    def record(ev: dict):
        events.append({"t": round(time.time() - t0, 3), **ev})

    async with websockets.connect(args.url, max_size=16 * 1024 * 1024) as ws:
        tx: asyncio.Queue[bytes] = asyncio.Queue()

        async def sender():
            while True:
                frame = await tx.get()
                await ws.send(frame)

        send_task = asyncio.create_task(sender())

        async def do_abort():
            await asyncio.sleep(0.3)
            log(">> 发送 abort（模拟短按 BOOT）")
            await ws.send(json.dumps({"type": "abort"}))
            record({"type": "client_abort"})

        async def receiver():
            nonlocal speaking_started, abort_task
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    audio_out.extend(msg)
                    if not speaking_started:
                        speaking_started = True
                        log(f"收到首包 TTS 音频 {len(msg)} B")
                        record({"type": "audio_first", "bytes": len(msg)})
                        if want_abort:
                            abort_task = asyncio.create_task(do_abort())
                    continue
                ev = json.loads(msg)
                et = ev.get("type")
                record(ev)
                if et == "state":
                    log("state:", ev["state"])
                elif et == "asr":
                    log("ASR:", ev["text"])
                elif et == "delta":
                    sys.stdout.write(ev["text"])
                    sys.stdout.flush()
                elif et == "tts_start":
                    log(f"TTS 开始 {ev.get('sample_rate')} Hz")
                elif et == "tts_end":
                    log("TTS 结束")
                    if args.playback_done:
                        await ws.send(json.dumps({"type": "playback_done"}))
                        record({"type": "client_playback_done"})
                    done.set()
                elif et == "playback_stop":
                    log("收到 playback_stop（打断生效，客户端应清空播放缓冲）")
                    done.set()
                elif et == "capture":
                    log("收到 capture（网关请求拍照）")
                    if args.auto_image:
                        data = base64.b64encode(Path(args.auto_image).read_bytes()).decode()
                        await ws.send(json.dumps({"type": "image", "format": "jpeg", "data": data}))
                        record({"type": "client_image"})
                elif et in ("ready", "image_ack", "error", "pong"):
                    log(et, ev)
                    if et == "error":
                        done.set()
            done.set()

        recv = asyncio.create_task(receiver())
        await ws.send(
            json.dumps(
                {
                    "type": "hello",
                    "device": args.device_id,
                    "deviceId": args.device_id,
                    "version": args.version,
                    "sample_rate": RATE,
                }
            )
        )
        await asyncio.sleep(0.1)

        if args.image:
            data = base64.b64encode(Path(args.image).read_bytes()).decode()
            await ws.send(json.dumps({"type": "image", "format": "jpeg", "data": data}))
            await asyncio.sleep(0.1)

        if args.text:
            await ws.send(json.dumps({"type": "text", "text": args.text}, ensure_ascii=False))
        elif args.wav:
            pcm = load_wav_16k(args.wav)
            for i in range(0, len(pcm), FRAME_BYTES):
                await tx.put(pcm[i:i + FRAME_BYTES])
                if not args.fast:
                    await asyncio.sleep(FRAME_MS / 1000)
            log(f"已推流 {len(pcm) / 2 / RATE:.1f}s 音频")
        else:
            print("需要 --text 或 --wav")
            return
        stream_done.set()

        try:
            await asyncio.wait_for(done.wait(), timeout=args.timeout)
        except asyncio.TimeoutError:
            log("等待超时")
            record({"type": "timeout"})
        recv.cancel()
        send_task.cancel()
        if abort_task:
            abort_task.cancel()

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_bytes(bytes(audio_out))
    print(f"\n共收到 TTS 音频 {len(audio_out)} 字节，已写入 {args.out}")

    if args.json_log:
        Path(args.json_log).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_log).write_text(
            json.dumps({"device_id": args.device_id, "audio_bytes": len(audio_out), "events": events},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"事件序列已写入 {args.json_log}")


if __name__ == "__main__":
    asyncio.run(main())
