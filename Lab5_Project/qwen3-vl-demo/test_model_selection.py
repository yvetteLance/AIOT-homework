"""GPU 加速 (-ngl 99) 与纯 CPU (-ngl 0) 推理模式对比测试。"""
import argparse
import json
import subprocess
import threading
from pathlib import Path
import psutil
import requests

API_URL = "http://127.0.0.1:5000/api/query"
BASE_DIR = Path(__file__).resolve().parent


def _gpu_mem_mb() -> str:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        used, total = [x.strip() for x in out.split(",")]
        return f"{used} / {total} MiB"
    except Exception:
        return "N/A"


def run_once(mode_label: str, image_path: Path) -> dict:
    llama_p = next((p for p in psutil.process_iter(["name"]) if "llama-server" in (p.info.get("name") or "").lower()), None)
    psutil.cpu_percent(interval=None)

    stop_flag = False
    cpu_samples: list[float] = []
    rss_samples: list[float] = []

    def _sampler() -> None:
        while not stop_flag:
            cpu_samples.append(psutil.cpu_percent(interval=0.25))
            if llama_p:
                try:
                    rss_samples.append(llama_p.memory_info().rss / 1024 / 1024)
                except psutil.Error:
                    pass

    t = threading.Thread(target=_sampler, daemon=True)
    t.start()
    with open(image_path, "rb") as f:
        r = requests.post(
            API_URL,
            data={"prompt": "详细描述图片内容，包括物体、颜色、文字与布局。", "image_size": "medium"},
            files={"image": (image_path.name, f, "image/jpeg")},
            timeout=300,
        )
    stop_flag = True
    t.join(timeout=1.0)

    data = r.json()
    mem_mb = round(max(rss_samples) if rss_samples else 0.0, 1)
    cpu_pct = round(sum(cpu_samples) / len(cpu_samples), 1) if cpu_samples else 0.0
    vram = _gpu_mem_mb()
    res = {
        "mode": mode_label,
        "time": data.get("response_time"),
        "vram": vram,
        "rss_mb": mem_mb,
        "cpu_pct": cpu_pct,
        "reply_preview": str(data.get("response", data.get("error", "")))[:80],
    }
    print(f"[{mode_label}] time={res['time']}s | VRAM={vram} | RSS={mem_mb}MB | 系统CPU={cpu_pct}%")
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--single-mode", choices=["gpu", "cpu"], help="直接测试当前已启动的单个模式")
    args = parser.parse_args()
    img = BASE_DIR / "test.jpg"

    if args.single_mode:
        label = "GPU加速(-ngl 99)" if args.single_mode == "gpu" else "纯CPU(-ngl 0)"
        out = run_once(label, img)
        (BASE_DIR / f"_mode_{args.single_mode}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        input("1) 请确保 llama-server 已以 GPU 模式 (-ngl 99) 启动，按回车开始测试...")
        g = run_once("GPU加速(-ngl 99)", img)
        input("2) 请将 llama-server 切换为纯 CPU 模式 (-ngl 0) 并重启，按回车继续测试...")
        c = run_once("纯CPU(-ngl 0)", img)
        if g["time"] and c["time"]:
            print("加速比:", round(c["time"] / g["time"], 2), "倍")
