"""aiohttp REST + WebSocket (/ws/asr) application server for Lab 7 (port 8776)."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import time
import wave
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from bench import compute_cer, generate_report_files, load_corpus
from lifelog import parse_lifelog
from summarize import summarize_meeting
from translate import translate_text


def err_resp(msg: str, code: int) -> web.Response:
    return web.json_response({"error": msg, "code": code}, status=code)


def _extract_pcm_from_wav(raw: bytes) -> bytes:
    with wave.open(io.BytesIO(raw), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise ValueError("WAV 必须为 16bit 单声道")
        return wf.readframes(wf.getnframes())


def _parse_rate_pcm(body: bytes, is_wav: bool) -> tuple[bytes, float]:
    pcm = _extract_pcm_from_wav(body) if (is_wav or body[:4] == b"RIFF") else body
    audio_ms = round(len(pcm) / 32.0, 1)  # 16000 Hz * 2 B = 32 B/ms
    return pcm, audio_ms


@web.middleware
async def cors_and_error_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        return web.Response(status=204, headers=_cors_headers())
    try:
        resp = await handler(request)
    except web.HTTPException as exc:
        code = exc.status if exc.status in (400, 404, 413) else 500
        resp = err_resp(exc.reason or "request error", code)
    except Exception as exc:  # noqa: BLE001
        resp = err_resp(str(exc), 500)
    if not isinstance(resp, web.WebSocketResponse):
        resp.headers.update(_cors_headers())
    return resp


def _cors_headers() -> dict[str, str]:
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "*",
        "Access-Control-Expose-Headers": "X-TTS-First-Ms, X-TTS-Ms, X-Audio-Ms, X-RTF, X-Engine",
    }


def create_app(ctx: dict[str, Any]) -> web.Application:
    max_mb = int(ctx["cfg"].get("app_api", {}).get("max_body_mb", 32))
    app = web.Application(
        middlewares=[cors_and_error_middleware],
        client_max_size=max_mb * 1024 * 1024,
    )
    app["ctx"] = ctx

    async def health(request: web.Request) -> web.Response:
        c = request.app["ctx"]
        devs = list(c["connected_devices"].keys())
        return web.json_response(
            {
                "ok": True,
                "mode": "mock" if c["mock"] else "real",
                "asr_engine": c["asr_name"],
                "tts_engine": c["tts_name"],
                "protocol_version": c["cfg"]["server"].get("protocol_version", "1.1"),
                "device_port": int(c["cfg"]["server"].get("device_port", 8775)),
                "app_port": int(c["cfg"]["server"].get("app_port", 8776)),
                "connected_devices": devs,
                "uptime": round(time.time() - c["start_ts"], 1),
            }
        )

    async def asr_once(request: web.Request) -> web.Response:
        raw = await request.read()
        if not raw:
            return err_resp("empty audio body", 400)
        is_wav = request.query.get("format", "").lower() == "wav"
        try:
            pcm, audio_ms = _parse_rate_pcm(raw, is_wav)
        except Exception as exc:
            return err_resp(f"invalid audio: {exc}", 400)
        if not pcm:
            return err_resp("empty pcm samples", 400)

        c = request.app["ctx"]
        asr_base = c["asr"]
        if hasattr(asr_base, "warm"):
            await asr_base.warm()
        sess = asr_base.new_session()
        t0 = time.perf_counter()
        text = await sess.transcribe(pcm)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        rtf = round(ms / max(1.0, audio_ms), 4)
        return web.json_response(
            {
                "text": text,
                "ms": ms,
                "audio_ms": audio_ms,
                "rtf": rtf,
                "bytes": len(raw),
                "engine": c["asr_name"],
            }
        )

    async def ws_asr(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=16 * 1024 * 1024)
        await ws.prepare(request)
        c = request.app["ctx"]
        asr_base = c["asr"]
        if hasattr(asr_base, "warm"):
            await asr_base.warm()
        sess = asr_base.new_session()

        total_bytes = 0
        t_start = time.perf_counter()
        segments: list[str] = []
        last_partial = ""

        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    await ws.send_json({"type": "error", "message": "invalid json"})
                    continue
                mtype = data.get("type")
                if mtype == "start":
                    sess.reset()
                    segments.clear()
                    total_bytes = 0
                    last_partial = ""
                    t_start = time.perf_counter()
                    await ws.send_json({"type": "ready", "engine": c["asr_name"]})
                elif mtype == "stop":
                    tail = await sess.flush()
                    if tail and tail.strip():
                        segments.append(tail.strip())
                    full_text = "".join(segments).strip()
                    ms = round((time.perf_counter() - t_start) * 1000, 1)
                    audio_ms = round(total_bytes / 32.0, 1)
                    rtf = round(ms / max(1.0, audio_ms), 4)
                    await ws.send_json(
                        {
                            "type": "final",
                            "text": full_text,
                            "ms": ms,
                            "audio_ms": audio_ms,
                            "rtf": rtf,
                            "bytes": total_bytes,
                            "engine": c["asr_name"],
                        }
                    )
                elif mtype == "ping":
                    await ws.send_json({"type": "pong"})
                else:
                    await ws.send_json({"type": "error", "message": f"unknown type {mtype}"})
            elif msg.type == WSMsgType.BINARY:
                frame = bytes(msg.data)
                total_bytes += len(frame)
                seg = sess.feed(frame)
                if seg:
                    segments.append(seg)
                    last_partial = ""
                    await ws.send_json(
                        {
                            "type": "segment",
                            "text": seg,
                            "ms": round((time.perf_counter() - t_start) * 1000, 1),
                        }
                    )
                elif getattr(sess, "_rec", None) is not None and getattr(sess, "_stream", None) is not None:
                    cur = sess._rec.get_result(sess._stream).strip()
                    if cur and cur != last_partial:
                        last_partial = cur
                        await ws.send_json({"type": "partial", "text": cur})
            elif msg.type == WSMsgType.ERROR:
                break
        return ws

    async def tts_api(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        text = str((body or {}).get("text", "")).strip()
        if not text:
            return err_resp("text is required", 400)
        rate = float((body or {}).get("rate", 1.0) or 1.0)

        c = request.app["ctx"]
        tts_engine = c["tts"]
        if rate != 1.0 and hasattr(tts_engine, "voice"):
            from tts import PiperTTS
            tts_cfg = dict(c["cfg"]["tts"])
            tts_cfg["speed"] = rate
            tts_engine = PiperTTS(tts_cfg)

        t0 = time.perf_counter()
        first_ms: float | None = None
        buf = bytearray()
        async for chunk in tts_engine.stream(text):
            if first_ms is None:
                first_ms = round((time.perf_counter() - t0) * 1000, 1)
            buf.extend(chunk)
        total_ms = round((time.perf_counter() - t0) * 1000, 1)
        if first_ms is None:
            first_ms = total_ms
        pcm = bytes(buf)
        audio_ms = round(len(pcm) / 32.0, 1)
        rtf = round(total_ms / max(1.0, audio_ms), 4)

        if request.query.get("format", "").lower() == "json":
            return web.json_response(
                {
                    "first_ms": first_ms,
                    "total_ms": total_ms,
                    "audio_ms": audio_ms,
                    "rtf": rtf,
                    "engine": c["tts_name"],
                    "bytes": len(pcm),
                    "pcm_b64": base64.b64encode(pcm).decode("ascii"),
                }
            )
        headers = {
            "X-TTS-First-Ms": str(first_ms),
            "X-TTS-Ms": str(total_ms),
            "X-Audio-Ms": str(audio_ms),
            "X-RTF": str(rtf),
            "X-Engine": c["tts_name"],
        }
        return web.Response(body=pcm, content_type="application/octet-stream", headers=headers)

    async def meeting_summarize(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        if not str((body or {}).get("transcript", "")).strip():
            return err_resp("transcript is required", 400)
        c = request.app["ctx"]
        res = await summarize_meeting(c["llm"], c["store"], body, c["mock"])
        return web.json_response(res)

    async def meetings_list(request: web.Request) -> web.Response:
        limit = int(request.query.get("limit", 50))
        offset = int(request.query.get("offset", 0))
        q = request.query.get("q", "").strip()
        items, total = request.app["ctx"]["store"].list_meetings(limit, offset, q)
        return web.json_response({"items": items, "count": total})

    async def meeting_detail(request: web.Request) -> web.Response:
        rid = int(request.match_info["id"])
        item = request.app["ctx"]["store"].get_meeting(rid)
        return web.json_response(item) if item else err_resp("meeting not found", 404)

    async def meeting_delete(request: web.Request) -> web.Response:
        rid = int(request.match_info["id"])
        ok = request.app["ctx"]["store"].delete_meeting(rid)
        return web.json_response({"ok": True, "id": rid}) if ok else err_resp("meeting not found", 404)

    async def translate_api(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        text = str((body or {}).get("text", "")).strip()
        if not text:
            return err_resp("text is required", 400)
        tgt = (body or {}).get("target")
        if tgt not in (None, "", "zh", "en"):
            return err_resp("target must be zh or en", 400)
        c = request.app["ctx"]
        res = await translate_text(c["llm"], c["store"], body, c["mock"])
        return web.json_response(res)

    async def translations_list(request: web.Request) -> web.Response:
        limit = int(request.query.get("limit", 50))
        offset = int(request.query.get("offset", 0))
        q = request.query.get("q", "").strip()
        items, total = request.app["ctx"]["store"].list_translations(limit, offset, q)
        return web.json_response({"items": items, "count": total})

    async def translation_delete(request: web.Request) -> web.Response:
        rid = int(request.match_info["id"])
        ok = request.app["ctx"]["store"].delete_translation(rid)
        return web.json_response({"ok": True, "id": rid}) if ok else err_resp("translation not found", 404)

    async def lifelog_parse_api(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        if not str((body or {}).get("text", "")).strip():
            return err_resp("text is required", 400)
        c = request.app["ctx"]
        allowed = c["cfg"].get("app_api", {}).get("lifelog_categories", [])
        res = await parse_lifelog(c["llm"], c["store"], body, allowed, c["mock"])
        return web.json_response(res)

    async def lifelogs_list(request: web.Request) -> web.Response:
        limit = int(request.query.get("limit", 50))
        offset = int(request.query.get("offset", 0))
        q = request.query.get("q", "").strip()
        cat = request.query.get("category", "").strip()
        items, total = request.app["ctx"]["store"].list_lifelogs(limit, offset, q, cat)
        return web.json_response({"items": items, "count": total})

    async def lifelog_delete(request: web.Request) -> web.Response:
        rid = int(request.match_info["id"])
        ok = request.app["ctx"]["store"].delete_lifelog(rid)
        return web.json_response({"ok": True, "id": rid}) if ok else err_resp("lifelog not found", 404)

    async def lifelogs_stats(request: web.Request) -> web.Response:
        return web.json_response({"stats": request.app["ctx"]["store"].lifelog_stats()})

    async def bench_corpus(request: web.Request) -> web.Response:
        cdir = request.app["ctx"]["corpus_dir"]
        return web.json_response({"items": load_corpus(cdir)})

    async def bench_corpus_wav(request: web.Request) -> web.Response:
        item_id = request.match_info["id"]
        wav_path = request.app["ctx"]["corpus_dir"] / f"{item_id}.wav"
        if not wav_path.exists():
            return err_resp(f"corpus audio {item_id}.wav not found", 404)
        return web.Response(body=wav_path.read_bytes(), content_type="audio/wav")

    async def bench_submit(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        for req_k in ("engine", "kind"):
            if not str((body or {}).get(req_k, "")).strip():
                return err_resp(f"{req_k} is required", 400)
        kind = str(body["kind"]).strip().lower()
        ref_text = str(body.get("ref_text", ""))
        text = str(body.get("text", ""))
        lang = str(body.get("lang", "zh"))
        audio_ms = float(body.get("audio_ms", 0) or 0)
        total_ms = float(body.get("total_ms", 0) or 0)

        cer = compute_cer(ref_text, text, lang) if (kind == "asr" and ref_text) else None
        rtf = round(total_ms / audio_ms, 4) if audio_ms > 0 else None
        row = {
            "device": str(body.get("device", "flutter-app")),
            "platform": str(body.get("platform", "windows")),
            "engine": str(body["engine"]),
            "kind": kind,
            "item_id": str(body.get("item_id", "custom")),
            "ref_text": ref_text,
            "text": text,
            "first_ms": float(body.get("first_ms", 0) or 0),
            "total_ms": total_ms,
            "audio_ms": audio_ms,
            "bytes": int(body.get("bytes", 0) or 0),
            "cer": cer,
            "rtf": rtf,
            "notes": str(body.get("notes", "")),
        }
        rid = request.app["ctx"]["store"].insert_bench_run(row)
        return web.json_response({"ok": True, "id": rid, "cer": cer, "rtf": rtf})

    async def bench_runs(request: web.Request) -> web.Response:
        runs = request.app["ctx"]["store"].list_bench_runs()
        return web.json_response({"items": runs, "count": len(runs)})

    async def bench_clear(request: web.Request) -> web.Response:
        cnt = request.app["ctx"]["store"].clear_bench_runs()
        return web.json_response({"ok": True, "deleted": cnt})

    async def bench_report(request: web.Request) -> web.Response:
        c = request.app["ctx"]
        runs = c["store"].list_bench_runs()
        res = generate_report_files(runs, c["reports_dir"])
        fmt = request.query.get("format", "json").lower()
        if fmt == "html":
            return web.Response(text=Path(res["html_path"]).read_text(encoding="utf-8"), content_type="text/html")
        if fmt == "csv":
            return web.Response(text=Path(res["csv_path"]).read_text(encoding="utf-8"), content_type="text/csv")
        return web.json_response(res)

    async def device_say(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return err_resp("invalid json body", 400)
        text = str((body or {}).get("text", "")).strip()
        if not text:
            return err_resp("text is required", 400)
        target_id = str((body or {}).get("deviceId", "")).strip()
        c = request.app["ctx"]
        devs = c["connected_devices"]
        delivered_ids = []
        for dev_id, conn in list(devs.items()):
            if target_id and dev_id != target_id:
                continue
            try:
                conn.start_process(text=text)
                delivered_ids.append(dev_id)
            except Exception:
                pass
        return web.json_response({"ok": True, "delivered": len(delivered_ids), "devices": delivered_ids})

    async def not_found(request: web.Request) -> web.Response:
        return err_resp(f"not found: {request.path}", 404)

    app.router.add_get("/api/health", health)
    app.router.add_post("/api/asr", asr_once)
    app.router.add_get("/ws/asr", ws_asr)
    app.router.add_post("/api/tts", tts_api)
    app.router.add_post("/api/meeting/summarize", meeting_summarize)
    app.router.add_get("/api/meetings", meetings_list)
    app.router.add_get("/api/meetings/{id:\\d+}", meeting_detail)
    app.router.add_delete("/api/meetings/{id:\\d+}", meeting_delete)
    app.router.add_post("/api/translate", translate_api)
    app.router.add_get("/api/translations", translations_list)
    app.router.add_delete("/api/translations/{id:\\d+}", translation_delete)
    app.router.add_post("/api/lifelog/parse", lifelog_parse_api)
    app.router.add_get("/api/lifelogs", lifelogs_list)
    app.router.add_get("/api/lifelogs/stats", lifelogs_stats)
    app.router.add_delete("/api/lifelogs/{id:\\d+}", lifelog_delete)
    app.router.add_get("/api/bench/corpus", bench_corpus)
    app.router.add_get("/api/bench/corpus/{id}.wav", bench_corpus_wav)
    app.router.add_post("/api/bench/submit", bench_submit)
    app.router.add_get("/api/bench/runs", bench_runs)
    app.router.add_delete("/api/bench/runs", bench_clear)
    app.router.add_get("/api/bench/report", bench_report)
    app.router.add_post("/api/device/say", device_say)
    app.router.add_route("*", "/{tail:.*}", not_found)
    return app
