"""Optional installer for the local GPU pipelines. Run via setup-models.bat."""

import argparse
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

# The Windows embedded Python ignores PYTHONPATH and the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio import download, models, runtime  # noqa: E402


def engine(check_only=False):
    base = runtime.ENGINE
    repo, packages = base / "ComfyUI", base / "lib"
    revision = runtime.REVISION
    if not runtime.PYTHON.is_file():
        raise ValueError("请将 FORM_PYTHON 指向 SF3D 的 Python 可执行文件。")
    if not (repo / "comfy/sd.py").is_file() and not check_only:
        if not (repo / ".git").is_dir():
            subprocess.run(["git", "init", str(repo)], check=True)
        subprocess.run(
            ["git", "fetch", "--depth", "1", "https://github.com/Comfy-Org/ComfyUI.git", revision],
            cwd=repo,
            check=True,
        )
        subprocess.run(["git", "checkout", "--detach", "FETCH_HEAD"], cwd=repo, check=True)
    if (
        not repo.is_dir()
        or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip() != revision
    ):
        raise ValueError(f"请检查 {repo} 的版本。需要 ComfyUI {revision}。")
    if not check_only and (not runtime.READY.exists() or not (packages / "comfy_kitchen").is_dir()):
        subprocess.run(
            [
                str(runtime.PYTHON),
                "-s",
                "-m",
                "pip",
                "install",
                "--target",
                str(packages),
                "--no-deps",
                "--no-compile",
                "--upgrade",
                "--timeout",
                "120",
                "-r",
                str(runtime.ROOT / "requirements-image.txt"),
            ],
            check=True,
        )
    subprocess.run(
        runtime.image_command("--probe"), check=True, env=dict(os.environ, HF_HUB_OFFLINE="1")
    )
    runtime.READY.touch()


def smoke_test(model_id):
    out = runtime.ROOT / ".studio" / "checks" / model_id
    out.mkdir(parents=True, exist_ok=True)
    runtime.run(
        "render",
        out,
        model=model_id,
        seed=4821,
        prompt="Single matte orange insulated bottle, silver neck and dark cap, studio product photograph on white",
    )
    print(f"{model_id} 出图测试完成，见 {out / 'render.png'}")


@contextmanager
def announce(choices):
    """Expire an interrupted install automatically, even after a power loss."""
    download.MODELS.mkdir(parents=True, exist_ok=True)
    status = download.MODELS / "installing"
    status.write_text(" ".join(choices), encoding="ascii")
    stop = threading.Event()

    def heartbeat():
        while not stop.wait(15):
            status.touch()

    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        status.unlink(missing_ok=True)


def install(args):
    engine(args.check)
    if args.engine_only:
        return
    choices = list(models.PIPELINES) if args.model == "all" else [args.model]
    with announce(choices):
        prepare(choices, args)


def prepare(choices, args):
    checked = set()
    for model_id in choices:
        pipeline = models.PIPELINES[model_id]
        print(pipeline.name)
        for k in pipeline.assets().values():
            if k in checked:
                continue
            if args.check:
                path = models.weight_path(k)
                if not path.is_file() or download.checksum(path) != download.MANIFEST[k]["sha256"]:
                    raise ValueError(f"缺失或校验失败，请检查 {path}。")
                print(f"{k} OK")
            else:
                download.fetch(k, source=args.source)
            checked.add(k)
        if args.test:
            smoke_test(model_id)


def main():
    from filelock import FileLock, Timeout

    parser = argparse.ArgumentParser(description="安装或验证形序本地出图模型")
    parser.add_argument("model", choices=["all", *models.PIPELINES], nargs="?", default="all")
    parser.add_argument("--source", choices=["modelscope", "huggingface"], default="modelscope")
    parser.add_argument("--engine-only", action="store_true", help="仅准备推理环境")
    parser.add_argument("--check", action="store_true", help="仅校验，不下载")
    parser.add_argument("--test", action="store_true", help="校验成功后逐个测试出图")
    args = parser.parse_args()
    runtime.ENGINE.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(runtime.ENGINE / "install.lock", timeout=0):
            install(args)
    except Timeout:
        sys.exit("已有安装任务正在运行，请等待完成。")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"安装或检测失败。{exc}")


if __name__ == "__main__":
    main()
