"""四种图片分辨率（tiny/small/medium/large）性能与资源占用测试（实时采样峰值 CPU 与内存）。"""
import json
import threading
import time
from pathlib import Path
import psutil
import requests

API_URL = "http://127.0.0.1:5000/api/query"
SIZE_MAP = {"tiny": "250x250", "small": "512x512", "medium": "768x768", "large": "1024x1024"}
BASE_DIR = Path(__file__).resolve().parent


def _find_llama_proc() -> psutil.Process | None:
    for p in psutil.process_iter(["name"]):
        if "llama-server" in (p.info.get("name") or "").lower():
            return p
    return None


def test_size(image_path: Path, size: str) -> dict:
    llama_p = _find_llama_proc()
    psutil.cpu_percent(interval=None)
    if llama_p:
        llama_p.cpu_percent(interval=None)

    stop_flag = False
    cpu_samples: list[float] = []
    rss_samples: list[float] = []

    def _sampler() -> None:
        while not stop_flag:
            cpu_samples.append(psutil.cpu_percent(interval=0.2))
            if llama_p:
                try:
                    rss_samples.append(llama_p.memory_info().rss / 1024 / 1024)
                except psutil.Error:
                    pass

    sampler_thread = threading.Thread(target=_sampler, daemon=True)
    sampler_thread.start()

    t0 = time.time()
    with open(image_path, "rb") as f:
        resp = requests.post(
            API_URL,
            data={"prompt": "请描述图片中的物体、颜色和文字内容。", "image_size": size},
            files={"image": (image_path.name, f, "image/jpeg")},
            timeout=180,
        )
    elapsed = round(time.time() - t0, 2)
    stop_flag = True
    sampler_thread.join(timeout=1.0)

    data = resp.json()
    mem_mb = round(max(rss_samples) if rss_samples else (llama_p.memory_info().rss / 1024 / 1024 if llama_p else 0.0), 1)
    avg_cpu = round(sum(cpu_samples) / len(cpu_samples), 1) if cpu_samples else 0.0
    return {
        "size": size,
        "resolution": SIZE_MAP[size],
        "response_time": data.get("response_time", elapsed),
        "mem_mb": mem_mb,
        "cpu_usage": avg_cpu,
        "success": resp.status_code == 200 and "error" not in data,
    }


if __name__ == "__main__":
    img = BASE_DIR / "test.jpg"
    all_res = []
    print("尺寸\t分辨率\t\t响应时间(s)\t进程内存(MB)\t系统CPU(%)\t成功")
    for sz in ["tiny", "small", "medium", "large"]:
        res = test_size(img, sz)
        all_res.append(res)
        print(f"{res['size']}\t{res['resolution']}\t{res['response_time']}\t\t{res['mem_mb']}\t\t{res['cpu_usage']}\t\t{res['success']}")
    (BASE_DIR / "_size_results.json").write_text(json.dumps(all_res, ensure_ascii=False, indent=2), encoding="utf-8")
