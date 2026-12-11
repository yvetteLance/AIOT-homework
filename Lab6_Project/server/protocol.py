"""网关协议常量与握手解析（v1.1）。

协议文档见 server/protocol.md。这里只放常量与握手校验，避免消息名散落在各处。
"""
from __future__ import annotations

PROTOCOL_VERSION = "1.1"

# 设备 → 网关
C_HELLO = "hello"
C_START = "start"
C_END = "end"
C_TEXT = "text"
C_IMAGE = "image"
C_ABORT = "abort"
C_PLAYBACK_DONE = "playback_done"
C_PING = "ping"

# 网关 → 设备
S_READY = "ready"
S_STATE = "state"
S_ASR = "asr"
S_CAPTURE = "capture"
S_DELTA = "delta"
S_TTS_START = "tts_start"
S_TTS_END = "tts_end"
S_PLAYBACK_STOP = "playback_stop"
S_IMAGE_ACK = "image_ack"
S_PONG = "pong"
S_ERROR = "error"


def parse_hello(msg: dict, peer_ip: str, server_cfg: dict) -> tuple[str, str, str | None]:
    """校验握手消息。

    返回 ``(device_id, version, error)``；``error`` 非空时握手失败，
    值为下发给设备的 error message（``device not allowed`` / ``unauthorized``）。
    """
    allowed = server_cfg.get("allowed_devices") or []
    if allowed and peer_ip not in allowed:
        return "", "1.0", "device not allowed"

    secret = str(server_cfg.get("shared_secret") or "")
    if secret and str(msg.get("secret") or "") != secret:
        return "", "1.0", "unauthorized"

    device_id = str(msg.get("deviceId") or f"{msg.get('device', 'device')}@{peer_ip}")
    version = str(msg.get("version") or "1.0")
    return device_id, version, None


def supports_capture(version: str) -> bool:
    """1.0 设备没有 ``capture`` 处理能力，视觉意图需降级为纯文本回答。"""
    try:
        parts = [int(x) for x in str(version).split(".")[:2]]
    except ValueError:
        return False
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts) >= (1, 1)
