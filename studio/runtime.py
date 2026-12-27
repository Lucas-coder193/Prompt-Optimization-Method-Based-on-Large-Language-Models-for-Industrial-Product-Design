"""Detect local installations. Never import ComfyUI into the web server."""

import json
import os
import subprocess
import threading
from pathlib import Path

from . import models

ROOT = Path(__file__).resolve().parents[1]
PACK = Path(os.getenv("FORM_PACK", ROOT.parent / "SD_Program")).resolve()
SD = PACK / "sd-webui-aki-v4.9.1"
SF = Path(os.getenv("FORM_SF3D", PACK / "SF3D")).resolve()
PYTHON = Path(os.getenv("FORM_PYTHON", SF / "python_embeded" / "python.exe"))
COMFY = SF / "ComfyUI"
CACHE = Path(os.getenv("HF_HUB_CACHE", SF / "HuggingFaceHub"))
GPU_LOCK = threading.Lock()
ENGINE = ROOT / ".studio" / "engine"
REVISION = "3640a9fa3db75e9cfc47a5f6f80e20f0ed6008ed"
READY = ENGINE / (REVISION + ".ready")


def image_command(output):
    return [
        str(PYTHON),
        "-X",
        "utf8",
        "-s",
        str(ROOT / "studio/image_worker.py"),
        str(ENGINE / "ComfyUI"),
        str(ENGINE / "lib"),
        str(output),
    ]


def image_models():
    engine_ready = (
        PYTHON.is_file()
        and READY.is_file()
        and (ENGINE / "ComfyUI/comfy/sd.py").is_file()
        and (ENGINE / "lib/comfy_kitchen").is_dir()
    )
    return models.catalog(features()["sd"], engine_ready)


def checkpoint():
    if os.getenv("FORM_CHECKPOINT"):
        return Path(os.environ["FORM_CHECKPOINT"]).resolve()
    for root in (SD / "models" / "Stable-diffusion", COMFY / "models" / "checkpoints"):
        for file in sorted(root.glob("*.safetensors")):
            return file
    return None


def features():
    ckpt = checkpoint()
    engine = PYTHON.is_file() and (COMFY / "nodes.py").is_file()
    return {
        "sd": ckpt.name
        if engine and ckpt and ckpt.is_file() and ckpt.suffix == ".safetensors"
        else None,
        "sf3d": engine
        and (COMFY / "custom_nodes/stable-fast-3d/sf3d/system.py").is_file()
        and any((CACHE / "models--stabilityai--stable-fast-3d/snapshots").glob("*/model.safetensors")),
        "rembg": PYTHON.is_file(),
    }


def run(task, folder, **params):
    available = features()
    command = [str(PYTHON), "-s", str(ROOT / "studio/worker.py"), task, str(folder), str(COMFY)]
    model_id = params.get("model", "sd15")
    name = "SD 1.5"
    if task == "render" and model_id != "sd15":
        if model_id not in models.PIPELINES:
            raise ValueError("未知的出图模型。")
        pipeline = models.PIPELINES[model_id]
        name = pipeline.name
        status = next(item for item in image_models() if item["id"] == model_id)
        if not status["ready"]:
            raise ValueError(f"{name} 未就绪。{status['detail']}")
        command = image_command(folder)
        params.update(pipeline.options())
        params.pop("negative", None)
    elif task == "render":
        if not available["sd"]:
            raise ValueError("未找到本地 SD 权重或 ComfyUI，请配置 FORM_CHECKPOINT 和 FORM_SF3D。")
        params["checkpoint"] = str(checkpoint())
    elif task == "sf3d" and not available["sf3d"]:
        raise ValueError("未找到 SF3D 和本地权重，请检查 FORM_SF3D 或选择轮廓建模。")
    elif not PYTHON.is_file():
        raise ValueError("未配置抠图环境，请上传透明 PNG 或使用纯色背景。")

    env = dict(
        os.environ, HF_HUB_CACHE=str(CACHE), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONUTF8="1"
    )
    # Let each worker exit and release VRAM before the next stage.
    with GPU_LOCK:
        try:
            proc = subprocess.run(
                command,
                env=env,
                cwd=SF if SF.is_dir() else ROOT,
                input=json.dumps(params),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ValueError("本地模型十分钟内未完成，请检查模型缓存和可用显存。") from None
    if proc.returncode:
        print(proc.stderr[-1800:])
        if "out of memory" in proc.stderr.lower() or "1455" in proc.stderr:
            if task == "render":
                raise ValueError(f"{name} 内存或显存不足，请关闭其他占用内存的程序。")
            raise ValueError("显存不足，请退出占用显存的软件并调低纹理分辨率。")
        raise ValueError(
            {
                "segment": "抠图失败，请检查 rembg 和 U²-Net 缓存，或改用透明 PNG。",
                "render": f"{name} 生成失败，请检查 ComfyUI、显卡和模型。",
                "sf3d": "SF3D 重建失败，请检查模型缓存、CUDA 和主体轮廓。",
            }[task]
        )
