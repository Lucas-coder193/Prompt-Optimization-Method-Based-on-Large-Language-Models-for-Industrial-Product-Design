"""GPU tasks run in the isolated SF3D Python environment, one at a time."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def segment(folder):
    import rembg

    session = rembg.new_session("u2net", providers=["CPUExecutionProvider"])
    with Image.open(folder / "input.png") as img:
        rembg.remove(img.convert("RGB"), session=session).save(folder / "object.png")


def reconstruct(folder, options):
    import torch
    from sf3d.system import SF3D
    from sf3d.utils import resize_foreground

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    model = (
        SF3D.from_pretrained(
            "stabilityai/stable-fast-3d", config_name="config.yaml", weight_name="model.safetensors"
        )
        .eval()
        .cuda()
    )
    image = resize_foreground(Image.open(folder / "object.png").convert("RGBA"), 0.85)
    with (
        torch.no_grad(),
        torch.autocast("cuda", dtype=torch.bfloat16, enabled=torch.cuda.is_bf16_supported()),
    ):
        mesh, _ = model.run_image(
            image, bake_resolution=options["texture"], remesh="none", vertex_count=-1
        )
    if not len(mesh.faces):
        raise ValueError("Empty SF3D output")
    mesh.export(folder / "raw.glb", include_normals=True)


def render(folder, options):
    import comfy.sd
    import nodes
    import torch

    with torch.inference_mode():
        model, clip, vae, _ = comfy.sd.load_checkpoint_guess_config(
            options["checkpoint"], output_vae=True, output_clip=True
        )
        encode = nodes.CLIPTextEncode().encode
        (positive,) = encode(clip, options["prompt"])
        (negative,) = encode(clip, options["negative"])
        (latent,) = nodes.EmptyLatentImage().generate(512, 512)
        (samples,) = nodes.common_ksampler(
            model, options["seed"], 20, 6.0, "dpmpp_2m", "karras", positive, negative, latent
        )
        pixels = vae.decode(samples["samples"])[0].cpu().numpy()
        Image.fromarray(np.clip(pixels * 255, 0, 255).astype(np.uint8)).save(folder / "render.png")


if __name__ == "__main__":
    task, location, comfy = sys.argv[1:]
    sys.argv = sys.argv[:1]  # ComfyUI parses the process arguments at import time.
    sys.path.insert(0, comfy)
    sys.path.insert(0, str(Path(comfy) / "custom_nodes" / "stable-fast-3d"))
    directory = Path(location)
    if task == "segment":
        segment(directory)
    else:
        {"sf3d": reconstruct, "render": render}[task](directory, json.load(sys.stdin))
