import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from studio import download, image_worker, models, runtime
from studio.server import app


class ImageRouting(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Form-Studio": "1"})
        self.body = dict(text="  matte orange flask  ", seed=42, view="front")

    def test_route_and_old_default(self):
        with patch.object(runtime, "run") as run:
            for key in (None, "sd15", "ming", "flux2", "z-image"):
                with self.subTest(model=key):
                    body = self.body if key is None else dict(self.body, model=key)
                    res = self.client.post("/render", json=body)
                    self.assertEqual(res.status_code, 200)
                    self.assertEqual(res.json()["model"], key or "sd15")
                    self.assertEqual(res.json()["seed"], 42)
                    self.assertEqual(run.call_args.kwargs["model"], key or "sd15")
                    self.assertIn("orthographic front view", run.call_args.kwargs["prompt"])

    def test_reject_unknown_and_missing_without_fallback(self):
        with (
            patch.object(runtime.subprocess, "run") as run,
            patch.object(
                runtime, "image_models", return_value=[dict(id="ming", ready=False, detail="等待下载")]
            ),
        ):
            self.assertEqual(
                self.client.post("/render", json=dict(self.body, model="../../test")).status_code, 422
            )
            res = self.client.post("/render", json=dict(self.body, model="ming"))
            self.assertEqual(res.status_code, 400)
            self.assertIn("等待下载", res.json()["error"])
            run.assert_not_called()

    def test_catalog_and_worker(self):
        with (
            patch.object(runtime, "features", return_value={"sd": None}),
            patch.object(runtime, "image_models", return_value=models.catalog(None, True)) as catalog,
            patch.object(runtime.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run,
        ):
            for row in catalog.return_value[1:]:
                row["ready"] = True
            rows = self.client.get("/models").json()
            self.assertEqual([r["id"] for r in rows], ["sd15", "z-image", "flux2", "ming"])
            self.assertFalse(rows[0]["ready"])
            self.assertEqual(len({a for p in models.PIPELINES.values() for a in p.assets().values()}), 8)
            for model_id, clip, steps in (
                ("ming", "QWEN_IMAGE", 12),
                ("z-image", "LUMINA2", 8),
                ("flux2", "FLUX2", 4),
            ):
                with self.subTest(model=model_id):
                    runtime.run(
                        "render", "directory", model=model_id, prompt="水壶", negative="text", seed=88
                    )
                    command = run.call_args.args[0]
                    self.assertIn("image_worker.py", " ".join(command))
                    options = json.loads(run.call_args.kwargs["input"])
                    self.assertEqual(
                        (options["model"], options["clip_type"], options["steps"]),
                        (model_id, clip, steps),
                    )
                    self.assertEqual((options["prompt"], options["seed"]), ("水壶", 88))
                    self.assertNotIn("negative", options)
                    self.assertNotIn("checkpoint", options)
                    for role in ("vae", "encoder", "diffusion"):
                        self.assertEqual(Path(options[role]).parent, download.MODELS)

    def test_ming_uses_file_backed_encoder(self):
        comfy = MagicMock()
        torch = MagicMock()
        comfy.utils.load_safetensors.return_value = ({"weight": 1}, {})
        comfy.utils.convert_old_quants.return_value = ({"weight": 1}, {})
        with patch.dict(sys.modules, {"comfy": comfy, "comfy.sd": comfy.sd, "torch": torch}):
            for key, pipeline in models.PIPELINES.items():
                image_worker.encode(dict(model=key, prompt="bottle", **pipeline.options()))
        comfy.utils.load_safetensors.assert_called_once_with(
            models.PIPELINES["ming"].options()["encoder"]
        )
        comfy.sd.load_text_encoder_state_dicts.assert_called_once()
        self.assertEqual(comfy.sd.load_clip.call_count, 2)

    def test_ming_attention_on_older_cuda(self):
        spec = dict(model="ming", **models.PIPELINES["ming"].options())
        comfy = MagicMock()
        torch = MagicMock()
        key = "layers.0.attention.comfy_attention.config"
        for cuda in ("12.4", "13.0"):
            torch.version.cuda = cuda
            comfy.utils.load_safetensors.return_value = ({"layer.weight": 1, key: 2}, {"config": "ming"})
            with patch.dict(sys.modules, {"comfy": comfy, "comfy.sd": comfy.sd, "torch": torch}):
                image_worker.load_diffusion(spec)
            args = comfy.sd.load_diffusion_model_state_dict.call_args
            self.assertIn("layer.weight", args.args[0])
            self.assertEqual(args.kwargs["metadata"], {"config": "ming"})
            self.assertEqual(key in args.args[0], cuda == "13.0")

    def test_legacy_worker(self):
        with (
            patch.object(runtime, "features", return_value={"sd": "old.safetensors"}),
            patch.object(runtime, "checkpoint", return_value=Path("old.safetensors")),
            patch.object(runtime.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run,
        ):
            runtime.run("render", "directory", seed=42, negative="shadow", prompt="flask")
            self.assertIn("render", run.call_args.args[0])
            options = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(options["checkpoint"], "old.safetensors")
            self.assertEqual(options["negative"], "shadow")


class LocalWeights(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        manifest = {
            k: {**v, "size": 8, "sha256": hashlib.sha256(b"abcdefgh").hexdigest()}
            for k, v in download.MANIFEST.items()
        }
        for attr, value in (("MODELS", self.root), ("MANIFEST", manifest), ("CHUNK", 4)):
            p = patch.object(download, attr, value)
            p.start()
            self.addCleanup(p.stop)

    def test_partial_files_and_shared_encoder(self):
        pipeline = models.PIPELINES["z-image"]
        for key in pipeline.assets().values():
            p = models.weight_path(key)
            p.with_suffix(".partial").write_bytes(b"abcdefgh")
            p.with_suffix(".ranges").write_text("1\n")
        rows = models.catalog(None, True)
        self.assertFalse(any(row["ready"] for row in rows))
        self.assertEqual([row["progress"] for row in rows[1:]], [50, 16, 0])
        for key in pipeline.assets().values():
            models.weight_path(key).write_bytes(b"abcdefgh")
        self.assertEqual(
            [row["ready"] for row in models.catalog(None, True)], [False, True, False, False]
        )
        self.assertFalse(models.catalog(None, False)[1]["ready"])
        models.weight_path(pipeline.encoder).write_bytes(b"short")
        self.assertFalse(models.catalog(None, True)[1]["ready"])

    def test_resume_and_check_before_publish(self):
        path = models.weight_path("ae")
        part = path.with_suffix(".partial")
        record = path.with_suffix(".ranges")
        part.write_bytes(b"abcd____")
        record.write_text("0\n")
        requests = MagicMock()
        reply = requests.get.return_value.__enter__.return_value
        reply.status_code = 206
        reply.headers = {"Content-Range": "bytes 4-7/8"}
        reply.iter_content.return_value = [b"efgh"]
        with patch.dict(sys.modules, requests=requests):
            download.fetch("ae", self.root)
            self.assertEqual(requests.get.call_count, 1)
            self.assertEqual(requests.get.call_args.kwargs["headers"]["Range"], "bytes=4-7")
            self.assertEqual(path.read_bytes(), b"abcdefgh")
            self.assertFalse(record.exists())
            path.write_bytes(b"badbytes")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                download.fetch("ae", self.root)
            path.replace(part)
            record.write_text("0\n1\n")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                download.fetch("ae", self.root)
            self.assertFalse(path.exists())
            self.assertEqual(record.read_text(), "")
