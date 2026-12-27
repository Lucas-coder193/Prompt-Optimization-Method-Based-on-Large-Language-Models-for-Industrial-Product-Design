import base64
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import trimesh
from fastapi.testclient import TestClient
from PIL import Image

from studio import batch, geometry, prompts, sample
from studio.server import app


def image(mask):
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[..., 3] = mask * 255
    return Image.fromarray(rgba)


def uri(img):
    out = io.BytesIO()
    img.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


class Shapes(unittest.TestCase):
    def test_flat_background_and_hole(self):
        rgb = np.full((90, 70, 3), 250, dtype=np.uint8)
        rgb[10:80, 20:50] = 30
        rgb[30:60, 28:42] = 250
        rgb[1, 1] = 0
        result = geometry.crop(geometry.foreground(Image.fromarray(rgb)))
        self.assertEqual(result.shape, (70, 30))
        self.assertFalse(result[35, 15])

    def test_empty(self):
        for mode in ("RGB", "RGBA"):
            with self.assertRaises(ValueError):
                geometry.foreground(Image.new(mode, (100, 100)))

    def test_lathe_scale_and_file_units(self):
        mesh, report = geometry.lathe(geometry.foreground(sample.flask()), 96)
        with tempfile.TemporaryDirectory() as tmp:
            report = geometry.export(mesh, Path(tmp), 200, report)
            self.assertTrue(report["watertight"])
            glb = trimesh.load(str(Path(tmp, "model.glb")), force="mesh")
            stl = trimesh.load(str(Path(tmp, "model.stl")))
            self.assertAlmostEqual(stl.extents[2], 200, places=3)
            self.assertAlmostEqual(glb.extents[1], 0.2, places=5)
            self.assertAlmostEqual(glb.extents[0], glb.extents[2])
            self.assertTrue(stl.is_volume)
            self.assertEqual(glb.visual.kind, "vertex")

    def test_three_views_with_asymmetric_step(self):
        # In the right view, the front of the product is on the left.
        f = np.ones((60, 40), bool)
        r = np.ones((60, 30), bool)
        r[:30, 15:] = False
        t = np.ones((30, 40), bool)
        model, info = geometry.hull(*map(image, (f, r, t)), 96)
        self.assertEqual(set(info["coverage"].values()), {1.0})
        self.assertTrue(model.is_volume)
        self.assertAlmostEqual(model.extents[2] / model.extents[1], 0.5, places=2)
        self.assertGreater(model.center_mass[2], model.bounds.mean(0)[2])
        self.assertLess(model.center_mass[1], model.bounds.mean(0)[1])

    def test_hull_rejects_inconsistent_silhouettes_with_warning(self):
        f = np.ones((60, 40), bool)
        r = np.ones((60, 30), bool)
        t = np.ones((80, 40), bool)
        _, info = geometry.hull(*map(image, (f, r, t)), 96)
        self.assertTrue(info["warnings"])

    def test_support_alignment(self):
        mesh = trimesh.creation.cylinder(1, 4, sections=64)
        mesh = mesh.subdivide().subdivide().subdivide()
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(-75), [1, 0, 0]))
        info = geometry.refine(mesh)
        self.assertAlmostEqual(info["level_angle"], 15, delta=1.5)
        self.assertTrue(mesh.is_watertight)


class PromptTests(unittest.TestCase):
    def test_views_and_seed_groups(self):
        jobs = batch.plan(["black camera", "red camera"], True)
        self.assertEqual([n for _, n in jobs], [0, 0, 0, 1, 1, 1])
        self.assertIn("front view", jobs[0][0])
        self.assertIn("right side view", jobs[1][0])
        self.assertIn("top view", jobs[2][0])
        self.assertTrue(all("black camera" in p for p, i in jobs if i == 0))

    @patch("studio.batch.optimize")
    def test_counts(self, mock):
        mock.side_effect = lambda msg, n, style: [msg + str(i) for i in range(n)]
        self.assertEqual(len(batch.variations("3D {prompt}::4 color::3", 1, "", "fan")), 12)
        self.assertEqual(mock.call_args_list[0].args[0], "3D fan")
        self.assertEqual(
            batch.variations("shape::color", 2, "", ""), ["shape0, color0", "shape1, color1"]
        )
        mock.reset_mock()
        with self.assertRaises(ValueError):
            batch.variations("shape::16 color::16", 1, "", "")
        mock.assert_not_called()

    @patch.dict(os.environ, {"OPENAI_API_KEY": "dummy", "CODEX_API_KEY": "dummy"})
    @patch("studio.prompts._cli", return_value="codex")
    def test_no_api_key_and_result_validation(self, _):
        def call(args, tmp, timeout, text=None):
            if args[1] == "login":
                return SimpleNamespace(returncode=0, stdout="", stderr="Logged in using ChatGPT")
            self.assertIn("read-only", args)
            self.assertIn("--ignore-user-config", args)
            self.assertNotIn("metal cup", args)
            Path(tmp, "answer.json").write_text(json.dumps({"prompts": ["silver cup"]}))
            return SimpleNamespace(returncode=0)

        self.assertNotIn("OPENAI_API_KEY", prompts._env())
        with patch("studio.prompts._call", side_effect=call):
            self.assertEqual(prompts.optimize("metal cup"), ["silver cup"])
            with self.assertRaises(ValueError):
                prompts.optimize("metal cup", 2)

    @patch("studio.prompts.signed_in", return_value=False)
    @patch("studio.prompts._call")
    def test_no_login(self, call, _):
        with self.assertRaises(ValueError):
            prompts.optimize("demo")
        call.assert_not_called()


class LocalAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self.headers = {"X-Form-Studio": "1"}

    def test_origin_and_invalid_requests(self):
        self.assertEqual(self.client.post("/optimize", json={"text": "test"}).status_code, 400)
        self.assertEqual(self.client.get("/", headers={"host": "elsewhere.test"}).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/model", headers={**self.headers, "origin": "http://other"}, json={}
            ).status_code,
            403,
        )
        for body, code in [
            ({"height": 0}, 422),
            ({"resolution": 512}, 422),
            ({"method": "hull"}, 400),
            ({"front": "file:///tmp/test"}, 400),
            ({"front": "data:image/png;base64,%%%"}, 400),
        ]:
            response = self.client.post(
                "/model",
                headers=self.headers,
                json={"method": "lathe", "front": "/example", "height": 200, **body},
            )
            self.assertEqual(response.status_code, code, response.text[:100])

    def test_upload_to_mesh_and_download(self):
        response = self.client.post("/cutout", headers=self.headers, json={"front": uri(sample.flask())})
        result = self.client.post(
            "/model",
            headers=self.headers,
            json={"front": response.json()["url"], "method": "lathe", "height": 220, "resolution": 96},
        ).json()
        self.assertTrue(result["watertight"])
        glb = self.client.get(result["url"] + ".glb?save=true")
        self.assertEqual(glb.content[:4], b"glTF")
        self.assertIn("attachment", glb.headers["content-disposition"])
        with tempfile.TemporaryDirectory() as tmp, patch("studio.server.EXPORTS", Path(tmp)):
            path = "/save/" + result["id"] + "/glb"
            first = self.client.post(path, headers=self.headers, json={}).json()["file"]
            second = self.client.post(path, headers=self.headers, json={}).json()["file"]
            self.assertNotEqual(first, second)
            self.assertEqual(Path(tmp, first).read_bytes(), glb.content)
            self.assertEqual(
                self.client.post(path + "x", headers=self.headers, json={}).status_code, 422
            )
        stl = self.client.get(result["url"] + ".stl")
        self.assertEqual(len(stl.content), 84 + 50 * result["faces"])
        self.assertEqual(self.client.get(result["url"].replace("/model", "/raw.glb")).status_code, 404)

    def test_bracket_demo(self):
        request = {k: "/example/" + k for k in ("front", "right", "top")}
        request.update(method="hull", height=90, resolution=160)
        response = self.client.post("/model", headers=self.headers, json=request)
        result = response.json()
        self.assertTrue(result["watertight"])
        self.assertGreater(min(result["coverage"].values()), 0.98)
        np.testing.assert_allclose(result["dimensions"], [140, 90, 108], atol=2)

    def test_three_images_via_api(self):
        def rect(h, w):
            return uri(image(np.pad(np.ones((h, w), bool), 8)))

        request = {
            "front": rect(80, 40),
            "right": rect(80, 20),
            "top": rect(20, 40),
            "height": 160,
            "resolution": 96,
            "method": "hull",
        }
        result = self.client.post("/model", headers=self.headers, json=request).json()
        self.assertEqual(result["warnings"], [])
        np.testing.assert_allclose(result["dimensions"], [80, 160, 40], atol=0.1)
