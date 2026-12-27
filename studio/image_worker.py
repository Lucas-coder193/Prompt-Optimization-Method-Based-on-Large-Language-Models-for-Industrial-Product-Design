"""Isolated inference for split checkpoints. Never import this engine into SF3D or WebUI."""

import gc
import json
import logging
import sys
from pathlib import Path


def initialize(engine, packages, *, mapped=False):
    sys.path[:0] = [engine, packages]
    if mapped:
        # Register the file mapper before importing Comfy's storage modules.
        import comfy_aimdo.control

        if not comfy_aimdo.control.init():
            raise RuntimeError("Ming-Image requires the ComfyUI file mapper")
    sys.argv = [
        sys.argv[0],
        "--disable-dynamic-vram",
        "--disable-pinned-memory",
        "--use-pytorch-cross-attention",
        "--disable-xformers",
    ]
    import comfy.options

    comfy.options.enable_args_parsing()
    import torch

    if torch.__version__.startswith("2.5."):
        # The SF3D bundle only registers typing.List with its custom-op schema parser.
        from typing import List

        from torch._library.infer_schema import SUPPORTED_PARAM_TYPES

        for item in (int, bool, float, torch.Tensor):
            SUPPORTED_PARAM_TYPES[list[item]] = SUPPORTED_PARAM_TYPES[List[item]]

    import comfy.quant_ops
    import comfy.sample
    import comfy.sd
    from comfy_extras import nodes_flux, nodes_model_advanced

    if len(nodes_flux.get_schedule(4, 48**2)) != 5 or not nodes_model_advanced.ModelSamplingAuraFlow:
        raise RuntimeError("ComfyUI sampling nodes unavailable")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    if not comfy.quant_ops._CK_AVAILABLE:
        raise RuntimeError("comfy-kitchen unavailable")
    if not hasattr(comfy.sd.TEModel, "MING_IMAGE"):
        raise RuntimeError("ComfyUI needs Ming-Image 0.2 support")
    logging.info("Engine ready on %s", torch.cuda.get_device_name())


def release():
    import comfy.model_management as mm

    mm.unload_all_models()
    gc.collect()
    mm.soft_empty_cache()


def encode(spec):
    import comfy.sd
    import torch

    clip_type = comfy.sd.CLIPType[spec["clip_type"]]
    options = {"initial_device": torch.device("cpu")}
    if spec["model"] == "ming":
        # Windows can commit a full copy of the 12.8 GB Ling checkpoint on open.
        # Keep its expert weights in read-only, file-backed storage instead.
        state, metadata = comfy.utils.load_safetensors(spec["encoder"])
        state, _ = comfy.utils.convert_old_quants(state, model_prefix="", metadata=metadata)
        clip = comfy.sd.load_text_encoder_state_dicts(
            [state], clip_type=clip_type, model_options=options
        )
    else:
        clip = comfy.sd.load_clip(
            ckpt_paths=[spec["encoder"]], clip_type=clip_type, model_options=options
        )
    return clip.encode_from_tokens_scheduled(clip.tokenize(spec["prompt"]))


def load_diffusion(spec):
    import comfy.sd
    import torch

    if spec["model"] != "ming":
        return comfy.sd.load_diffusion_model(spec["diffusion"])

    state, metadata = comfy.utils.load_safetensors(spec["diffusion"])
    # The checkpoint requests CUDA 13 attention even when the engine has
    # disabled those kernels. Keep INT8 weights and use PyTorch SDPA on CUDA 12.
    if int(torch.version.cuda.split(".")[0]) < 13:
        for key in list(state):
            if key.endswith(".comfy_attention.config"):
                del state[key]
    return comfy.sd.load_diffusion_model_state_dict(state, metadata=metadata)


def denoise(spec, positive):
    import comfy.sample
    import torch
    from comfy_extras import nodes_flux, nodes_model_advanced

    model = load_diffusion(spec)
    side, steps, seed = spec["size"], spec["steps"], spec["seed"]
    sigmas = None
    if spec["model"] == "z-image":
        (model,) = nodes_model_advanced.ModelSamplingAuraFlow().patch_aura(model, shift=3.0)
    elif spec["model"] == "ming":
        (model,) = nodes_model_advanced.ModelSamplingFlux().patch(model, 1.15, 0.5, side, side)
    elif spec["model"] == "flux2":
        sigmas = nodes_flux.get_schedule(steps, (side // 16) ** 2)
    else:
        raise ValueError("Unsupported image model")
    # Comfy's latent format handles FLUX.2's packed channels and Ming's single-frame dimension.
    latent = comfy.sample.fix_empty_latent_channels(
        model, torch.zeros((1, 4, side // 8, side // 8)), downscale_ratio_spacial=8
    )
    noise = comfy.sample.prepare_noise(latent, seed)
    # With CFG=1 the sampler skips the unconditional branch, but both inputs must be iterable.
    return comfy.sample.sample(
        model,
        noise,
        steps,
        1.0,
        spec["sampler"],
        "simple",
        positive,
        positive,
        latent,
        sigmas=sigmas,
        seed=seed,
        disable_pbar=True,
    )


def decode(spec, samples):
    import comfy.sd
    import numpy as np
    from PIL import Image

    state, metadata = comfy.utils.load_torch_file(spec["vae"], return_metadata=True)
    vae = comfy.sd.VAE(sd=state, metadata=metadata)
    vae.throw_exception_if_invalid()
    pixels = vae.decode(samples)
    while pixels.ndim > 3:
        pixels = pixels[0]
    pixels = pixels.float().cpu().numpy()
    if not np.isfinite(pixels).all() or np.ptp(pixels[..., :3]) < 0.001:
        raise ValueError("Invalid image from VAE")
    return Image.fromarray(np.clip(255 * pixels, 0, 255).astype(np.uint8))


def main():
    engine, packages, output = sys.argv[1:]
    logging.basicConfig(level=logging.INFO)
    if output == "--probe":
        initialize(engine, packages, mapped=True)
        return
    spec = json.load(sys.stdin)
    initialize(engine, packages, mapped=spec["model"] == "ming")
    import torch

    with torch.inference_mode():
        logging.info("Encoding prompt")
        positive = encode(spec)
        release()
        logging.info("Sampling %s", spec["model"])
        samples = denoise(spec, positive)
        del positive
        release()
        logging.info("Decoding image")
        image = decode(spec, samples)
        if image.size != (spec["size"], spec["size"]):
            raise ValueError(f"Unexpected image size {image.size}")
        image.save(Path(output) / "render.png")


if __name__ == "__main__":
    main()
