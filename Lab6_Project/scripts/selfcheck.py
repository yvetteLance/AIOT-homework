#!/usr/bin/env python3
"""Lab5 端到端自检：mock 链路断言 + 可选真实链路冒烟。

用法：
  python scripts/selfcheck.py            # 自起 mock 网关（8799）并跑全部断言
  python scripts/selfcheck.py --real     # 额外对 127.0.0.1:8765 的真实网关做冒烟

mock 断言：
  A1 事件序列 ready → state → asr → delta → tts_start → 二进制 → tts_end
  A2 abort 后 1 s 内收到 playback_stop，且其后不再有二进制音频
  A3 文本含视觉词时收到 capture，回图后收到 image_ack 并完成回复
  A4 非法 JSON / 未知 type 返回 error
  A5 playback_done 后 1 s 内可开始下一轮（不依赖 8 s 兜底）
  A6 协议 1.0 设备不下发 capture（向后兼容）
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import websockets

LAB = Path(__file__).resolve().parents[1]
MOCK_PORT = 8799
MOCK_URL = f"ws://127.0.0.1:{MOCK_PORT}"
REAL_URL = "ws://127.0.0.1:8765"
RATE = 16000
FRAME_BYTES = 640


def tone_frames(seconds: float = 1.0, amp: float = 0.35) -> list[bytes]:
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    pcm = (amp * np.sin(2 * math.pi * 500 * t) * 32767).astype(np.int16).tobytes()
    return [pcm[i:i + FRAME_BYTES] for i in range(0, len(pcm), FRAME_BYTES)]


def make_jpeg() -> bytes:
    """生成一张最小测试图；没有 Pillow 时返回 None（跳过 A3 的回图）。"""
    try:
        import io

        from PIL import Image, ImageDraw

        img = Image.new("RGB", (320, 240), "white")
        d = ImageDraw.Draw(img)
        d.rectangle([40, 40, 140, 140], fill="red")
        d.ellipse([170, 50, 290, 170], fill="blue")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


async def hello(ws, device: str, version: str = "1.1"):
    await ws.send(json.dumps({"type": "hello", "device": device, "deviceId": device,
                              "version": version, "sample_rate": RATE}))


async def run_turn(url: str, text: str, version: str = "1.1", auto_image: bytes | None = None,
                   send_playback_done: bool = False, timeout: float = 30):
    """跑一轮文本对话，返回 (事件列表, 音频字节数, 二进制到达时刻列表)。"""
    events: list[dict] = []
    audio = 0
    binary_times: list[float] = []
    done = asyncio.Event()
    t0 = time.monotonic()

    async with websockets.connect(url, max_size=16 * 1024 * 1024) as ws:
        await hello(ws, "selfcheck", version)

        async def recv():
            nonlocal audio
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    audio += len(msg)
                    binary_times.append(time.monotonic() - t0)
                    continue
                ev = json.loads(msg)
                events.append(ev)
                if ev.get("type") == "capture" and auto_image is not None:
                    await ws.send(json.dumps({
                        "type": "image", "format": "jpeg",
                        "data": base64.b64encode(auto_image).decode(),
                    }))
                elif ev.get("type") == "tts_end":
                    if send_playback_done:
                        await ws.send(json.dumps({"type": "playback_done"}))
                    done.set()
                elif ev.get("type") == "error":
                    done.set()

        task = asyncio.create_task(recv())
        await asyncio.sleep(0.1)
        await ws.send(json.dumps({"type": "text", "text": text}, ensure_ascii=False))
        try:
            await asyncio.wait_for(done.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            events.append({"type": "timeout"})
        task.cancel()
    return events, audio, binary_times


def types_of(events: list[dict]) -> list[str]:
    return [e.get("type") for e in events]


# ---------------- 断言 ----------------
async def a1_event_sequence(url: str) -> str:
    events, audio, _ = await run_turn(url, "你好")
    ts = types_of(events)
    assert ts and ts[0] == "ready", f"首事件应为 ready，实际 {ts[:3]}"
    for need in ("state", "asr", "delta", "tts_start", "tts_end"):
        assert need in ts, f"缺少事件 {need}: {ts}"
    assert ts.index("asr") < ts.index("tts_start"), "asr 应先于 tts_start"
    assert ts.index("tts_start") < ts.index("tts_end"), "tts_start 应先于 tts_end"
    assert audio >= 3200, f"音频过少: {audio}"
    return f"事件序列正确，音频 {audio} B"


async def a2_abort(url: str) -> str:
    events: list[dict] = []
    audio_after_abort = 0
    abort_at = None
    stop_at = None
    got_audio = asyncio.Event()
    done = asyncio.Event()

    async with websockets.connect(url, max_size=16 * 1024 * 1024) as ws:
        await hello(ws, "selfcheck-abort")

        async def recv():
            nonlocal audio_after_abort, abort_at, stop_at
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    got_audio.set()
                    if abort_at is not None:
                        audio_after_abort += len(msg)
                    continue
                ev = json.loads(msg)
                events.append(ev)
                if ev.get("type") == "playback_stop":
                    stop_at = time.monotonic()
                    done.set()

        task = asyncio.create_task(recv())
        await asyncio.sleep(0.1)
        await ws.send(json.dumps({"type": "text", "text": "请讲一段很长的话"}, ensure_ascii=False))
        await asyncio.wait_for(got_audio.wait(), timeout=15)
        abort_at = time.monotonic()
        await ws.send(json.dumps({"type": "abort"}))
        try:
            await asyncio.wait_for(done.wait(), timeout=3)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(0.5)
        task.cancel()

    assert stop_at is not None, "未收到 playback_stop"
    assert stop_at - abort_at <= 1.0, f"playback_stop 延迟 {stop_at - abort_at:.2f}s > 1s"
    assert audio_after_abort == 0, f"abort 后仍收到 {audio_after_abort} B 音频"
    return f"playback_stop 延迟 {stop_at - abort_at:.2f}s，abort 后无音频"


async def a3_capture(url: str) -> str:
    jpeg = make_jpeg()
    if jpeg is None:
        return "跳过（未安装 Pillow，无法生成测试图）"
    events, audio, _ = await run_turn(url, "看看这是什么", auto_image=jpeg)
    ts = types_of(events)
    assert "capture" in ts, f"未收到 capture: {ts}"
    assert "image_ack" in ts, f"未收到 image_ack: {ts}"
    assert "tts_end" in ts, f"未完成回复: {ts}"
    return f"capture → image_ack → 回复完成（{audio} B）"


async def a4_errors(url: str) -> str:
    got: list[str] = []
    async with websockets.connect(url, max_size=16 * 1024 * 1024) as ws:
        await hello(ws, "selfcheck-err")

        async def recv():
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    continue
                ev = json.loads(msg)
                if ev.get("type") == "error":
                    got.append(ev.get("message", ""))

        task = asyncio.create_task(recv())
        await asyncio.sleep(0.1)
        await ws.send("这不是 JSON")
        await ws.send(json.dumps({"type": "nope"}))
        await asyncio.sleep(0.6)
        task.cancel()
    assert len(got) >= 2, f"应收到 2 条 error，实际 {got}"
    return f"error ×{len(got)}: {got}"


async def a5_playback_done(url: str) -> str:
    """播放完成后上报 playback_done，应立即恢复监听并识别下一句。"""
    asr_text = ""
    done = asyncio.Event()
    async with websockets.connect(url, max_size=16 * 1024 * 1024) as ws:
        await hello(ws, "selfcheck-resume")

        async def recv():
            nonlocal asr_text
            async for msg in ws:
                if isinstance(msg, (bytes, bytearray)):
                    continue
                ev = json.loads(msg)
                if ev.get("type") == "asr":
                    asr_text = ev.get("text", "")
                    done.set()
                elif ev.get("type") == "tts_end":
                    await ws.send(json.dumps({"type": "playback_done"}))

        task = asyncio.create_task(recv())
        await asyncio.sleep(0.1)
        await ws.send(json.dumps({"type": "text", "text": "你好"}, ensure_ascii=False))
        await asyncio.sleep(0.8)
        t0 = time.monotonic()
        for frame in tone_frames(1.0):
            await ws.send(frame)
            await asyncio.sleep(0.02)
        try:
            await asyncio.wait_for(done.wait(), timeout=1.0)
        except asyncio.TimeoutError:
            pass
        task.cancel()
    assert asr_text, "playback_done 后 1 s 内未恢复监听（仍在等 8 s 兜底）"
    return f"playback_done 后立即恢复监听，识别={asr_text!r}"


async def a6_legacy_no_capture(url: str) -> str:
    events, _, _ = await run_turn(url, "看看这是什么", version="1.0", timeout=15)
    ts = types_of(events)
    assert "capture" not in ts, f"1.0 设备不应收到 capture: {ts}"
    assert "tts_end" in ts, f"1.0 设备应降级为纯文本回答: {ts}"
    return "1.0 设备未收到 capture，已降级纯文本回答"


async def real_smoke(url: str) -> str:
    """真实链路冒烟：第 1 轮含冷启动（< 8 s），第 2 轮为稳态（< 3 s）。"""
    out = []
    for label, limit in (("冷启动", 8.0), ("稳态", 3.0)):
        events, audio, binary_times = await run_turn(url, "你好", timeout=60)
        ts = types_of(events)
        assert "asr" in ts, f"{label}：缺少 asr: {ts}"
        asr = next(e for e in events if e.get("type") == "asr")
        assert asr.get("text"), f"{label}：ASR 文本为空"
        assert audio > 0, f"{label}：未收到 TTS 音频"
        first = min(binary_times) if binary_times else 99
        assert first < limit, f"{label}：首字延迟 {first:.2f}s ≥ {limit}s"
        out.append(f"{label} {first:.2f}s/{audio}B")
    return "，".join(out)


# ---------------- 运行器 ----------------
def wait_port(port: int, timeout: float = 20) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.3)
    return False


async def run_all(real: bool) -> int:
    checks = [
        ("A1 事件序列", a1_event_sequence),
        ("A2 abort 打断", a2_abort),
        ("A3 capture 视觉", a3_capture),
        ("A4 错误处理", a4_errors),
        ("A5 playback_done 恢复", a5_playback_done),
        ("A6 1.0 兼容", a6_legacy_no_capture),
    ]
    failures = 0
    for name, fn in checks:
        try:
            detail = await fn(MOCK_URL)
            print(f"[PASS] {name}: {detail}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"[FAIL] {name}: {exc}")

    if real:
        try:
            detail = await real_smoke(REAL_URL)
            print(f"[PASS] R1 真实链路冒烟: {detail}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"[FAIL] R1 真实链路冒烟: {exc}")
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="额外对真实网关做冒烟")
    ap.add_argument("--keep-log", action="store_true", help="保留 mock 网关日志")
    args = ap.parse_args()

    log_path = LAB / "selfcheck_mock.log"
    proc = subprocess.Popen(
        [sys.executable, "-u", str(LAB / "server" / "gateway.py"),
         "--mock", "--port", str(MOCK_PORT), "--log-file", str(log_path)],
        cwd=str(LAB), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    try:
        if not wait_port(MOCK_PORT):
            print("[FAIL] mock 网关未在 20 s 内就绪")
            return 1
        failures = asyncio.run(run_all(args.real))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        if not args.keep_log and log_path.exists():
            try:
                log_path.unlink(missing_ok=True)
            except OSError:
                pass

    print()
    print("自检结果:", "全部通过" if failures == 0 else f"{failures} 项失败")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
