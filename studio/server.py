"""Single-user loopback server. Persist only explicit exports."""

import base64
import io
import re
import secrets
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal

import trimesh
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

from . import geometry, prompts, runtime, sample

STATIC = Path(__file__).parent / "static"
TEMP = tempfile.TemporaryDirectory(prefix="form-studio-")
DATA = Path(TEMP.name)
sample.flask().save(DATA / "flask.png")
for direction in ("front", "right", "top"):
    sample.bracket(direction).save(DATA / f"{direction}.png")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
busy = threading.Lock()
app.mount("/static", StaticFiles(directory=STATIC))
app.mount("/three", StaticFiles(directory=runtime.ROOT / "node_modules" / "three"))


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host", "")
    origin = request.headers.get("origin")
    if not re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", host) or (
        origin and origin != f"http://{host}"
    ):
        return JSONResponse({"error": "仅支持本机访问。"}, 403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if request.headers.get("x-form-studio") != "1" or not size.isdigit() or int(size) > 26000000:
            return JSONResponse({"error": "请求无效或图片过大，请缩小后重试。"}, 400)
        if not busy.acquire(blocking=False):
            return JSONResponse({"error": "上一项任务还在运行，请稍后再试。"}, 409)
        try:
            return await call_next(request)
        finally:
            busy.release()
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/status")
def status():
    return dict(runtime.features(), codex=prompts.signed_in())


@app.get("/models")
def image_models():
    return runtime.image_models()


@app.get("/example")
def example():
    return FileResponse(DATA / "flask.png")


@app.get("/example/{view}")
def bracket(view: Literal["front", "right", "top"]):
    return FileResponse(DATA / f"{view}.png")


@app.get("/results/{job}/{file}")
def download(job: str, file: str, save: bool = False):
    if (
        re.fullmatch("[a-f0-9]{24}", job)
        and file in ("model.glb", "model.stl", "render.png", "object.png")
        and (DATA / job / file).is_file()
    ):
        return FileResponse(DATA / job / file, filename=file if save else None)
    return JSONResponse({"error": "找不到文件，请重新生成。"}, 404)


EXPORTS = runtime.ROOT / "exports"


@app.post("/save/{job}/{suffix}")
def save(job: str, suffix: Literal["glb", "stl"]):
    if not re.fullmatch("[a-f0-9]{24}", job):
        raise ValueError("无效的任务编号。")
    source = DATA / job / f"model.{suffix}"
    if not source.is_file():
        raise ValueError("模型不存在，请重新生成。")
    filename = f"Form-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.{suffix}"
    try:
        EXPORTS.mkdir(exist_ok=True)
        with source.open("rb") as src, (EXPORTS / filename).open("xb") as dst:
            shutil.copyfileobj(src, dst)
    except OSError:
        raise ValueError("无法写入项目的 exports 目录，请改用浏览器下载。") from None
    return {"file": filename}


def workspace():
    path = DATA / secrets.token_hex(12)
    path.mkdir()
    return path


class Brief(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/optimize")
def optimize(body: Brief):
    return {"prompt": prompts.optimize(body.text)[0]}


class Render(Brief):
    model: Literal["sd15", "z-image", "flux2", "ming"] = "sd15"
    seed: int = Field(ge=0, le=4294967295)
    view: Literal["product", "front", "right", "top"]


@app.post("/render")
def render(body: Render):
    folder = workspace()
    if not body.text.strip():
        raise ValueError("请先填写产品提示词。")
    prompt = prompts.view_prompt(body.text, body.view)
    runtime.run(
        "render", folder, model=body.model, prompt=prompt, negative=prompts.NEGATIVE, seed=body.seed
    )
    return {
        "url": f"/results/{folder.name}/render.png",
        "prompt": prompt,
        "seed": body.seed,
        "model": body.model,
    }


def decode(source):
    if source == "/example":
        return sample.flask()
    if source in ("/example/front", "/example/right", "/example/top"):
        return sample.bracket(source.split("/")[-1])
    if re.fullmatch("/results/[0-9a-f]{24}/(render|object)\\.png", source):
        path = DATA / source.removeprefix("/results/")
    else:
        if not re.match("^data:image/(png|jpeg|webp);base64,", source):
            raise ValueError("请上传 PNG、JPEG 或 WebP 图片。")
        path = io.BytesIO(base64.b64decode(source.split(",", 1)[1], validate=True))
    try:
        with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as img:
            if img.width * img.height > 16000000:
                raise ValueError("图片超过 1600 万像素，请缩小后重试。")
            return ImageOps.exif_transpose(img).convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("无法读取图片，请重新上传。") from None


class Input(BaseModel):
    front: str
    threshold: int = Field(34, ge=5, le=150)
    segment: bool = False


@app.post("/cutout")
def cutout(body: Input):
    folder = workspace()
    image = decode(body.front)
    if body.segment and image.getchannel("A").getextrema()[0] >= 128:
        image.thumbnail((1536, 1536))
        image.save(folder / "input.png")
        runtime.run("segment", folder)
        with Image.open(folder / "object.png") as im:
            image = im.copy()
    geometry.foreground(image, body.threshold).save(folder / "object.png")
    return {"url": f"/results/{folder.name}/object.png"}


class Reconstruction(Input):
    method: Literal["lathe", "hull", "sf3d"]
    level_base: bool = True
    right: str = ""
    top: str = ""
    height: float = Field(ge=1, le=10000)
    resolution: Literal[96, 160, 224] = 160
    texture: Literal[512, 1024, 2048] = 1024


@app.post("/model")
def model(body: Reconstruction):
    folder = workspace()
    if body.segment and body.method != "hull":
        body.front = cutout(body)["url"]
    front = geometry.foreground(decode(body.front), body.threshold)
    if body.method == "lathe":
        mesh, report = geometry.lathe(front, body.resolution)
    elif body.method == "hull":
        if not body.right or not body.top:
            raise ValueError("请补齐正面、右侧和顶部三张独立的轮廓图。")
        right, top = [geometry.foreground(decode(x), body.threshold) for x in (body.right, body.top)]
        mesh, report = geometry.hull(front, right, top, body.resolution)
    else:
        front.save(folder / "object.png")
        runtime.run("sf3d", folder, texture=body.texture)
        mesh = trimesh.load(str(folder / "raw.glb"), force="mesh", process=False)
        report = geometry.refine(mesh, body.level_base)
    report["id"] = folder.name
    report["url"] = f"/results/{folder.name}/model"
    return geometry.export(mesh, folder, body.height, report)
