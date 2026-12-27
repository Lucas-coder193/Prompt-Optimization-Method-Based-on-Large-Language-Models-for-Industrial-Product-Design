"""Built-in local text-to-image pipelines. The client supplies only a model ID."""

import time
from dataclasses import dataclass
from pathlib import Path

from . import download


@dataclass(frozen=True)
class Pipeline:
    name: str
    size: int
    steps: int
    sampler: str
    clip_type: str
    diffusion: str
    encoder: str
    vae: str

    def assets(self):
        return {"diffusion": self.diffusion, "encoder": self.encoder, "vae": self.vae}

    def options(self):
        return dict(
            size=self.size,
            steps=self.steps,
            sampler=self.sampler,
            clip_type=self.clip_type,
            **{role: str(weight_path(key)) for role, key in self.assets().items()},
        )


PIPELINES = {
    "z-image": Pipeline(
        "Z-Image Turbo",
        768,
        8,
        "res_multistep",
        "LUMINA2",
        "z_image_turbo_int8_convrot",
        "qwen_3_4b_fp8_mixed",
        "ae",
    ),
    "flux2": Pipeline(
        "FLUX.2 Klein 4B",
        768,
        4,
        "euler",
        "FLUX2",
        "flux-2-klein-4b-fp8",
        "qwen_3_4b_fp8_mixed",
        "flux2-vae",
    ),
    "ming": Pipeline(
        "Ming-Image 0.2 Design",
        1024,
        12,
        "euler",
        "QWEN_IMAGE",
        "ming_image_0.2_design_int8_convrot",
        "ming_image_0.2_ling_mini_2.0_w4a8",
        "ming_image_vae_bf16",
    ),
}


def weight_path(key):
    return download.MODELS / Path(download.MANIFEST[key]["path"]).name


def asset_status(key):
    """Only a verified download gets renamed to the final filename by the installer."""
    size = download.MANIFEST[key]["size"]
    path = weight_path(key)
    try:
        if path.is_file():
            return (size, True) if path.stat().st_size == size else (0, False)
        if path.with_suffix(".partial").stat().st_size == size:
            indices = set(map(int, path.with_suffix(".ranges").read_text().split()))
            chunk = download.CHUNK
            return sum(min(chunk, size - i * chunk) for i in indices if 0 <= i * chunk < size), False
    except (OSError, ValueError):
        pass
    return 0, False


def pending_models():
    status = download.MODELS / "installing"
    try:
        if time.time() - status.stat().st_mtime < 60:
            return status.read_text(encoding="ascii").split()
    except OSError:
        pass
    return []


def catalog(checkpoint, engine_ready):
    rows = [
        dict(
            id="sd15",
            name="SD 1.5",
            size=512,
            steps=20,
            ready=bool(checkpoint),
            detail=checkpoint or "未找到 SD 权重，请检查 FORM_CHECKPOINT 和 FORM_SF3D。",
        )
    ]
    queue = pending_models()
    assets = {k: asset_status(k) for k in download.MANIFEST}
    for key, pipe in PIPELINES.items():
        keys = pipe.assets().values()
        total = sum(download.MANIFEST[k]["size"] for k in keys)
        present = sum(assets[k][0] for k in keys)
        complete = all(assets[k][1] for k in keys)
        ready = engine_ready and complete
        progress = 100 if complete else min(99, present * 100 // total)
        detail = ""
        if not ready:
            if not complete:
                detail = f"权重 {present / 1e9:.1f} / {total / 1e9:.1f} GB"
            else:
                detail = "推理环境未就绪"
            if key in queue:
                detail += " · " + ("正在准备" if present else "排队中")
            else:
                detail += f"。安装或续传请运行 setup-models.bat {key}"
        rows.append(
            dict(
                id=key,
                name=pipe.name,
                size=pipe.size,
                steps=pipe.steps,
                ready=ready,
                progress=progress,
                pending=key in queue and not ready,
                detail=detail,
            )
        )
    return rows
