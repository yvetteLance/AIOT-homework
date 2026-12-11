#!/usr/bin/env python3
"""Lab5 学生版网关：WebSocket 接入 + 握手与消息分发。

与完整参考实现的区别：核心逻辑留有 4 处 TODO，需要学生补全。
TODO 索引（服务端）：
  TODO-S1  session.set_state   进入回复阶段时重置流式识别上下文（防回声）
  TODO-S2  session._on_frame   流式断句：送识别 → 判断句末 → 触发处理
  TODO-S3  dialog.process_turn 视觉意图：命中后请求设备拍照并等待图片
  TODO-S4  handle("end")       手动模式下 flush 剩余识别文本

协议见 server/protocol.md（v1.1）；不得新增 protocol.md 未声明的字段。
mock 模式用 ``--text`` 可先跑通链路；``--wav`` 需要先完成 TODO-S2。

启动：``python server/gateway.py [--mock] [--port 8765] [--log-file gw.log]``
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import sys
from pathlib import Path

import websockets
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asr import build_asr  # noqa: E402
from llm import build_llm  # noqa: E402
from protocol import (  # noqa: E402
    C_ABORT,
    C_END,
    C_HELLO,
    C_IMAGE,
    C_PING,
    C_PLAYBACK_DONE,
    C_START,
    C_TEXT,
    PROTOCOL_VERSION,
    S_IMAGE_ACK,
    S_PLAYBACK_STOP,
    S_PONG,
    S_READY,
    parse_hello,
)
from session import Conn  # noqa: E402
from tts import build_tts  # noqa: E402
from vad import EnergyVAD  # noqa: E402

LOG = logging.getLogger("lab5")
TTS_RATE = 16000


async def handle(ws, cfg: dict, engines: tuple):
    asr_base, tts, llm = engines
    # 先确保模型已加载（幂等），再为这条连接创建独立识别会话：
    # 模型共享、识别流独立，多设备同时接入不串扰，也不在事件循环里同步加载模型
    if hasattr(asr_base, "warm"):
        await asr_base.warm()
    conn = Conn(
        ws=ws,
        cfg=cfg,
        asr=asr_base.new_session(),
        tts=tts,
        llm=llm,
        vad=EnergyVAD(cfg["vad"]),
    )
    peer = getattr(ws, "remote_address", None)
    LOG.info("客户端连接: %s", peer)
    try:
        async for message in ws:
            if isinstance(message, (bytes, bytearray)):
                await conn.on_binary(bytes(message))
                continue
            try:
                msg = json.loads(message)
            except json.JSONDecodeError:
                await conn.send_error("invalid json")
                continue

            mtype = msg.get("type")
            if mtype == C_HELLO:
                peer_ip = peer[0] if peer else "unknown"
                device_id, version, error = parse_hello(msg, peer_ip, cfg["server"])
                if error:
                    LOG.warning("握手失败 %s: %s", peer_ip, error)
                    await conn.send_error(error)
                    break
                conn.device_id = device_id
                conn.protocol_version = version
                LOG.info("设备接入: %s (protocol=%s)", device_id, version)
                await conn.send_json(
                    {
                        "type": S_READY,
                        "sample_rate": TTS_RATE,
                        "mode": "mock" if cfg["server"].get("mock") else "real",
                        "protocol_version": PROTOCOL_VERSION,
                        "asr_engine": str(cfg["asr"].get("engine", "")),
                        "tts_engine": str(cfg["tts"].get("engine", "")),
                    }
                )
                if cfg["server"].get("hello_demo"):
                    conn.start_process(text="你好，这是一次设备自检")
            elif mtype == C_START:
                if conn.task and not conn.task.done():
                    conn.task.cancel()
                conn.asr.reset()
                conn.manual = True
                conn.utt_active = True
                await conn.set_state("listening")
            elif mtype == C_END:
                conn.manual = False
                if conn.utt_active:
                    # ===== TODO-S4（学生实现）=====
                    conn.utt_active = False
                    text = (await conn.asr.flush() or "").strip()
                    if text:
                        conn.start_process(text=text)
                    else:
                        await conn.set_state("idle")
            elif mtype == C_ABORT:
                conn.barged = True
                if conn.task and not conn.task.done():
                    conn.task.cancel()
                conn.utt_active = False
                conn.manual = False
                conn.asr.reset()
                conn.stats["aborts"] += 1
                conn.emit("abort")
                await conn.send_json({"type": S_PLAYBACK_STOP})
                await conn.set_state("idle")
            elif mtype == C_PLAYBACK_DONE:
                # 设备播放缓冲已排空，可以恢复上行麦克风
                conn.resume_listening()
            elif mtype == C_IMAGE:
                try:
                    conn.pending_image = base64.b64decode(msg.get("data", ""))
                    conn.image_ready.set()
                    await conn.send_json(
                        {"type": S_IMAGE_ACK, "bytes": len(conn.pending_image)}
                    )
                except Exception:  # noqa: BLE001
                    await conn.send_error("invalid image")
            elif mtype == C_TEXT:
                conn.start_process(text=str(msg.get("text", "")))
            elif mtype == C_PING:
                await conn.send_json({"type": S_PONG})
            else:
                await conn.send_error(f"unknown type {mtype}")
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        if conn.task and not conn.task.done():
            conn.task.cancel()
        conn.flush_metrics()
        LOG.info("客户端断开: %s (%s)", peer, conn.device_id or "-")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config.yaml"))
    parser.add_argument("--mock", action="store_true", help="强制 mock 模式")
    parser.add_argument("--hello-demo", action="store_true", help="设备 hello 后自动播一轮自检语音")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--log-file", help="额外把日志写入该文件（不依赖 shell 重定向）")
    args = parser.parse_args()

    handlers = [logging.StreamHandler()]
    if args.log_file:
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )
    with open(args.config, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    if args.mock:
        cfg["server"]["mock"] = True
        cfg["asr"]["engine"] = "mock"
        cfg["tts"]["engine"] = "mock"
    if args.hello_demo:
        cfg["server"]["hello_demo"] = True
    mock = bool(cfg["server"].get("mock"))
    host = args.host or cfg["server"]["host"]
    port = args.port or int(cfg["server"]["port"])

    engines = (
        build_asr(cfg["asr"], mock),
        build_tts(cfg["tts"], mock),
        build_llm(cfg["llm"], cfg.get("vision", {}), mock),
    )
    for engine in engines:
        if hasattr(engine, "warm"):
            # 后台预热 ASR 模型与 LLM，第一轮对话不用等冷启动
            asyncio.create_task(engine.warm())
    LOG.info("Lab5 网关启动 ws://%s:%d  mode=%s", host, port, "mock" if mock else "real")
    async with websockets.serve(
        lambda ws: handle(ws, cfg, engines),
        host,
        port,
        max_size=16 * 1024 * 1024,
        ping_interval=20,
        ping_timeout=20,
    ):
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    finally:
        from session import log_summary

        log_summary()
