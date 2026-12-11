"""LLM 客户端：连接 llama.cpp 的 OpenAI 兼容接口，支持流式与图片（多模态）。"""
from __future__ import annotations

import asyncio
import base64
import logging

LOG = logging.getLogger("lab5")


class OpenAICompatLLM:
    def __init__(self, cfg: dict, vision_cfg: dict | None = None):
        self.cfg = cfg
        self.vision_cfg = vision_cfg or {}
        self._client = None
        self._vision_client = None

    def _get_client(self):
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                base_url=self.cfg["base_url"], api_key=self.cfg.get("api_key", "sk-local")
            )
        return self._client

    def _get_vision_client(self):
        if self._vision_client is None:
            from openai import AsyncOpenAI

            v = self.vision_cfg
            self._vision_client = AsyncOpenAI(
                base_url=v["base_url"], api_key=v.get("api_key", "sk-local")
            )
        return self._vision_client

    async def warm(self):
        """预热：让 llama-server 提前完成首次请求的初始化，缩短第一轮首字延迟。"""
        try:
            await self._get_client().chat.completions.create(
                model=self.cfg["model"],
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=1,
                temperature=0.0,
                stream=False,
            )
        except Exception as exc:  # noqa: BLE001
            LOG.debug("LLM 预热失败：%s", exc)

    async def stream(self, text: str, image_jpeg: bytes | None = None):
        if image_jpeg:
            client = self._get_vision_client()
            model = self.vision_cfg.get("model", "qwen2.5-vl-3b-instruct")
            system = self.vision_cfg.get("system_prompt", "你是视觉助手，用中文简短回答。")
            max_tokens = int(self.vision_cfg.get("max_tokens", 256))
            b64 = base64.b64encode(image_jpeg).decode()
            user_content = [
                {"type": "text", "text": text},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]
        else:
            client = self._get_client()
            model = self.cfg["model"]
            system = self.cfg.get("system_prompt", "你是一个中文语音助手，回答简短口语化。")
            max_tokens = int(self.cfg.get("max_tokens", 256))
            user_content = text

        stream = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
            temperature=float(self.cfg.get("temperature", 0.6)),
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            piece = getattr(delta, "content", None)
            if piece:
                yield piece


class MockLLM:
    """不依赖模型，按字符流式返回固定回答。"""

    def __init__(self, text: str | None = None):
        self.text = text or (
            "你好，我是运行在局域网里的本地助手。"
            "现在是模拟模式，语音链路已经连通。你可以继续向我提问。"
        )

    async def stream(self, text: str, image_jpeg: bytes | None = None):
        if image_jpeg:
            self.text = "我看到了一张图片。模拟模式下我无法识别内容，但多模态链路已经打通。"
        for ch in self.text:
            await asyncio.sleep(0.012)
            yield ch


def build_llm(cfg: dict, vision_cfg: dict, mock: bool):
    if mock or cfg.get("engine") == "mock":
        return MockLLM()
    return OpenAICompatLLM(cfg, vision_cfg)
