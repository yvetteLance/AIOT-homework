#!/usr/bin/env python3
"""Lab 7 dual-port backend launcher: :8775 ESP32 WS v1.1 + :8776 APP REST/WS."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

import websockets
import yaml
from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = Path(__file__).resolve().parent
LAB6_SERVER = ROOT.parent / "Lab6_Project" / "server"

sys.path.insert(0, str(SERVER_DIR))
if LAB6_SERVER.is_dir():
    sys.path.insert(1, str(LAB6_SERVER))

from asr import build_asr  # noqa: E402
from llm import build_llm  # noqa: E402
from tts import build_tts  # noqa: E402
from vad import EnergyVAD  # noqa: E402
from protocol import (  # noqa: E402
    C_ABORT, C_END, C_HELLO, C_IMAGE, C_PING, C_PLAYBACK_DONE, C_START, C_TEXT,
    PROTOCOL_VERSION, S_IMAGE_ACK, S_PLAYBACK_STOP, S_PONG, S_READY, parse_hello,
)
from session import Conn  # noqa: E402
from records import RecordStore  # noqa: E402
from app_api import create_app  # noqa: E402

LOG = logging.getLogger("lab7")


def _resolve_model_paths(cfg: dict) -> None:
    """Resolve relative model paths against Lab7_Project root."""
    for section, key in (("asr", "model_dir"), ("asr", "download_root"), ("tts", "voice")):
        val = cfg.get(section, {}).get(key)
        if val and not Path(val).is_absolute():
            cfg[section][key] = str((ROOT / val).resolve())


async def handle_esp32(ws, cfg: dict, engines: tuple, connected_devices: dict):
    asr_base, tts, llm = engines
    if hasattr(asr_base, "warm"):
        await asr_base.warm()
    conn = Conn(
        ws=ws, cfg=cfg, asr=asr_base.new_session(), tts=tts, llm=llm, vad=EnergyVAD(cfg["vad"])
    )
    peer = getattr(ws, "remote_address", None)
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
                dev_id, secret, proto_ver = parse_hello(msg)
                expected = cfg["server"].get("shared_secret", "")
                if expected and secret != expected:
                    await conn.send_error("unauthorized")
                    await ws.close()
                    return
                conn.device_id = dev_id
                conn.protocol_version = proto_ver
                connected_devices[dev_id] = conn
                await conn.send_json(
                    {
                        "type": S_READY,
                        "sample_rate": int(cfg["server"]["sample_rate"]),
                        "mode": "mock" if cfg["server"].get("mock") else "real",
                        "protocol_version": PROTOCOL_VERSION,
                        "asr_engine": cfg["asr"].get("engine"),
                        "tts_engine": cfg["tts"].get("engine"),
                    }
                )
            elif mtype == C_TEXT:
                txt = (msg.get("text") or "").strip()
                if txt:
                    conn.start_process(text=txt)
            elif mtype == C_IMAGE:
                import base64
                raw_b64 = msg.get("data", "")
                if raw_b64:
                    img_bytes = base64.b64decode(raw_b64)
                    conn.on_image(img_bytes)
                    await conn.send_json({"type": S_IMAGE_ACK, "bytes": len(img_bytes)})
            elif mtype == C_START:
                conn.manual_mode = True
                await conn.set_state("listening")
            elif mtype == C_END:
                conn.manual_mode = False
                if conn.state == "listening":
                    text = await conn.asr.flush()
                    if text:
                        conn.start_process(text=text)
                    else:
                        await conn.set_state("idle")
            elif mtype == C_ABORT:
                await conn.abort_turn()
                await conn.send_json({"type": S_PLAYBACK_STOP})
            elif mtype == C_PLAYBACK_DONE:
                await conn.on_playback_done()
            elif mtype == C_PING:
                await conn.send_json({"type": S_PONG})
            else:
                await conn.send_error(f"unknown type {mtype}")
    finally:
        if conn.device_id and connected_devices.get(conn.device_id) is conn:
            connected_devices.pop(conn.device_id, None)
        if conn.task and not conn.task.done():
            conn.task.cancel()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "config.yaml"))
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--host")
    parser.add_argument("--device-port", type=int)
    parser.add_argument("--app-port", type=int)
    parser.add_argument("--log-file")
    args = parser.parse_args()

    handlers = [logging.StreamHandler()]
    if args.log_file:
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    if args.mock:
        cfg["server"]["mock"] = True
        cfg["asr"]["engine"] = "mock"
        cfg["tts"]["engine"] = "mock"
    _resolve_model_paths(cfg)

    mock = bool(cfg["server"].get("mock"))
    host = args.host or cfg["server"]["host"]
    device_port = args.device_port or int(cfg["server"].get("device_port", 8775))
    app_port = args.app_port or int(cfg["server"].get("app_port", 8776))

    engines = (
        build_asr(cfg["asr"], mock),
        build_tts(cfg["tts"], mock),
        build_llm(cfg["llm"], cfg.get("vision", {}), mock),
    )
    for eng in engines:
        if hasattr(eng, "warm"):
            asyncio.create_task(eng.warm())

    app_cfg = cfg.get("app_api", {})
    store = RecordStore(ROOT / app_cfg.get("db_path", "data/lab6.db"))
    connected_devices: dict[str, Conn] = {}
    ctx = {
        "cfg": cfg,
        "mock": mock,
        "asr": engines[0],
        "tts": engines[1],
        "llm": engines[2],
        "asr_name": "mock" if mock else cfg["asr"].get("engine", "sherpa"),
        "tts_name": "mock" if mock else cfg["tts"].get("engine", "piper"),
        "store": store,
        "connected_devices": connected_devices,
        "corpus_dir": ROOT / app_cfg.get("corpus_dir", "corpus"),
        "reports_dir": ROOT / app_cfg.get("reports_dir", "reports"),
        "start_ts": time.time(),
    }

    app = create_app(ctx)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, app_port)
    await site.start()

    LOG.info("Lab 7 双通道服务端启动 | APP http://%s:%d | ESP32 ws://%s:%d | mode=%s",
             host, app_port, host, device_port, "mock" if mock else "real")

    async with websockets.serve(
        lambda ws: handle_esp32(ws, cfg, engines, connected_devices),
        host, device_port, max_size=16 * 1024 * 1024, ping_interval=20, ping_timeout=20
    ):
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
