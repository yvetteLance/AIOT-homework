from pathlib import Path
import requests

API_URL = "http://127.0.0.1:5000/api/query"
BASE_DIR = Path(__file__).resolve().parent


def test_image(image_path: Path, prompt: str, size: str) -> None:
    with open(image_path, "rb") as f:
        resp = requests.post(
            API_URL,
            data={"prompt": prompt, "image_size": size},
            files={"image": (image_path.name, f)},
            timeout=180,
        )
    data = resp.json()
    print(f"[{image_path.name} | {size}] status={resp.status_code}, time={data.get('response_time')}s")
    if "error" in data:
        print("  ERROR:", data["error"])
    else:
        print("  RESPONSE:", data["response"][:120].replace("\n", " "))


if __name__ == "__main__":
    test_image(BASE_DIR / "test.jpg", "请用简短的中文描述这张图片的内容、主要颜色和文字信息。", "tiny")
    test_image(BASE_DIR / "test.png", "图片里有哪些主要元素和文字？请简要列出。", "small")
