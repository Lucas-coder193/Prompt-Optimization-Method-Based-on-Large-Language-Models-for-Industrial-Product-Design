"""Download pinned model assets to a local cache with resume and integrity checks."""

import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MANIFEST = json.loads(Path(__file__).with_name("weights.json").read_text("utf-8"))
MODELS = Path(
    os.getenv("FORM_WEIGHTS", Path(__file__).resolve().parents[1] / ".studio" / "weights")
).resolve()
CHUNK = 64 * 1024 * 1024


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(key, root=MODELS, workers=6, source="modelscope"):
    import requests

    asset = MANIFEST[key]
    size = asset["size"]
    root.mkdir(parents=True, exist_ok=True)
    path = root / Path(asset["path"]).name
    if path.exists():
        if path.stat().st_size != size or checksum(path) != asset["sha256"]:
            raise ValueError(f"{path} 校验失败，请移走该文件再重试。")
        print(f"{key} OK")
        return
    host, rev = ("modelscope.cn", "master") if source == "modelscope" else ("huggingface.co", "main")
    url = f"https://{host}/{asset['repo']}/resolve/{rev}/{asset['path']}"
    part = path.with_suffix(".partial")
    record = path.with_suffix(".ranges")
    count = (size + CHUNK - 1) // CHUNK
    finished = set()
    if part.exists() and record.exists() and part.stat().st_size == size:
        finished = set(map(int, record.read_text().split()))
    else:
        with part.open("wb") as f:
            f.truncate(size)
        record.write_text("")
    lock = threading.Lock()
    started = time.monotonic()
    received = 0
    cancelled = threading.Event()

    def piece(i):
        nonlocal received
        start, end = i * CHUNK, min(size, (i + 1) * CHUNK) - 1
        for attempt in range(6):
            if cancelled.is_set():
                return
            try:
                with requests.get(
                    url,
                    headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"},
                    stream=True,
                    timeout=(15, 60),
                ) as res:
                    res.raise_for_status()
                    if (
                        res.status_code != 206
                        or res.headers.get("Content-Range") != f"bytes {start}-{end}/{size}"
                    ):
                        raise ValueError("下载源未返回预期的文件区间")
                    with part.open("r+b") as out:
                        out.seek(start)
                        for chunk in res.iter_content(1024 * 1024):
                            if out.tell() + len(chunk) > end + 1:
                                raise ValueError("文件区间过长")
                            out.write(chunk)
                        if out.tell() != end + 1:
                            raise ValueError("文件区间不完整")
                break
            except (requests.RequestException, ValueError) as exc:
                print(f"{key} part {i} retry {attempt + 1}: {type(exc).__name__}", flush=True)
                if attempt == 5:
                    cancelled.set()
                    raise RuntimeError(f"无法下载 {key} 第 {i} 段，请稍后继续。") from None
                time.sleep(2**attempt)
        with lock:
            with record.open("a") as f:
                f.write(f"{i}\n")
            finished.add(i)
            received += end + 1 - start
            speed = received / 1e6 / max(time.monotonic() - started, 0.001)
            print(f"{key} {len(finished)}/{count} {speed:.1f} MB/s", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(piece, sorted(set(range(count)) - finished)))
    if checksum(part) != asset["sha256"]:
        record.write_text("")
        raise ValueError(f"{key} 校验失败，请重新下载。")
    part.replace(path)
    record.unlink()
    print(f"{key} OK", flush=True)
