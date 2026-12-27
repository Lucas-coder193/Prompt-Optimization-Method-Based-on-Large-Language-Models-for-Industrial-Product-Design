"""Silhouette reconstruction. Internal lengths are arbitrary until calibrated by height."""

import numpy as np
import trimesh
from PIL import Image
from scipy import ndimage as ndi
from skimage.measure import marching_cubes


def foreground(image, threshold=34):
    """Keep genuine alpha, otherwise segment a flat background by border color."""
    image = image.convert("RGBA")
    image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
    rgba = np.asarray(image)
    alpha = rgba[..., 3]
    if np.min(alpha) >= 128:
        rgb = rgba[..., :3].astype(np.float32)
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        distance = np.linalg.norm(rgb - np.median(border, axis=0), axis=-1)
        alpha = np.clip((distance - threshold + 3) * 42.5, 0, 255).astype(np.uint8)

    labels, count = ndi.label(alpha >= 128)
    if not count:
        raise ValueError("找不到主体，请上传透明 PNG 或高对比度纯色背景图。")
    sizes = np.bincount(labels.ravel())
    keep = sizes >= max(10, sizes[1:].max() * 0.002)
    keep[0] = False
    mask = keep[labels]
    y, x = np.nonzero(mask)
    if not len(y) or min(np.ptp(y), np.ptp(x)) < 6 or mask.mean() > 0.97:
        raise ValueError("主体太小或背景无法分离，请留出边距并检查抠图。")
    image.putalpha(Image.fromarray(np.where(ndi.binary_dilation(mask), alpha, 0)))
    return image


def crop(image):
    alpha = np.array(image.getchannel("A")) >= 128
    y, x = np.nonzero(alpha)
    if not len(x):
        raise ValueError("轮廓为空，请检查输入。")
    return alpha[y.min() : y.max() + 1, x.min() : x.max() + 1]


def lathe(image, resolution):
    """Rotate the smoothed outer radius. Horizontal holes and handles are intentionally ignored."""
    mask = crop(image)
    height, width = mask.shape
    left = mask.argmax(1)
    right = width - mask[:, ::-1].argmax(1)
    valid = np.flatnonzero(mask.any(axis=1))
    if len(valid) < height * 0.95:
        raise ValueError("轮廓上下断开，请提供一件完整的直立产品。")
    radii = (right - left) / 2
    rows = np.linspace(0, height - 1, resolution)
    r = np.interp(rows, valid, radii[valid])
    r = ndi.gaussian_filter1d(ndi.median_filter(r, 3), 0.9)
    profile = np.column_stack([r[::-1], rows])
    profile = np.vstack([[0, 0], profile, [0, height - 1]])
    mesh = trimesh.creation.revolve(profile, sections=resolution // 2)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))

    # Estimate a band color from the central part of every row, excluding the background.
    rgba = np.asarray(image)
    y, x = np.nonzero(rgba[..., 3] >= 128)
    rgb = rgba[y.min() : y.max() + 1, x.min() : x.max() + 1, :3]
    colors = []
    for i in valid:
        pad = int(radii[i] * 0.35)
        region = slice(left[i] + pad, right[i] - pad)
        colors.append(np.median(rgb[i, region][mask[i, region]], axis=0))
    index = height - 1 - mesh.vertices[:, 1]
    srgb = np.column_stack([np.interp(index, valid, channel) for channel in np.asarray(colors).T]) / 255
    # glTF vertex colors are linear, unlike the sRGB values read from the reference.
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    mesh.visual.vertex_colors = np.rint(linear * 255).astype(np.uint8)
    warnings = []
    if np.std((left[valid] + right[valid]) / 2) > width * 0.045:
        warnings.append("中心轴偏移较大，旋转体可能失真。带把手或非对称产品建议用 SF3D。")
    return mesh, {"warnings": warnings}


def _resize(mask, w, h):
    return np.asarray(Image.fromarray(mask).resize((w, h), Image.Resampling.NEAREST))


def hull(front, right, top, resolution):
    """Intersect three orthogonal silhouette volumes in [x, y, z]. +Y up, +Z front."""
    f, r, t = map(crop, (front, right, top))
    height, width = f.shape
    d_side = height * r.shape[1] / r.shape[0]
    d_top = width * t.shape[0] / t.shape[1]
    dims = np.array([width, height, np.sqrt(d_side * d_top)])
    nx, ny, nz = np.rint(dims / dims.max() * resolution).astype(int)
    if min(nx, ny, nz) < 5:
        raise ValueError("三视图长宽比差异太大，请检查视图顺序或提高分辨率。")
    f = _resize(f, nx, ny)[::-1].T
    r = _resize(r, nz, ny)[::-1, ::-1]
    t = _resize(t, nx, nz).T
    volume = f[:, :, None] & r[None, :, :] & t[:, None, :]
    if volume.sum() < 32:
        raise ValueError("三个方向没有有效交集，请检查方向、比例和主体。")
    coverage = {
        name: round(float(volume.any(axis=i).sum() / target.sum()), 3)
        for name, target, i in [("正面", f, 2), ("右侧", r, 0), ("顶部", t, 1)]
    }
    warnings = []
    if min(coverage.values()) < 0.90 or max(d_side, d_top) / min(d_side, d_top) > 1.15:
        warnings.append("视图之间存在比例或轮廓冲突，请确认右视图中正面朝左，俯视图中正面朝下。")
    field = ndi.gaussian_filter(np.pad(volume, 2).astype(np.float32), sigma=0.65)
    if field.max() <= 0.5:
        raise ValueError("交集太薄，请使用更清晰的视图。")
    verts, faces, _, _ = marching_cubes(field, level=0.5, allow_degenerate=False)
    mesh = trimesh.Trimesh(verts, faces)
    if mesh.volume < 0:
        mesh.invert()
    return mesh, {"coverage": coverage, "warnings": warnings}


def refine(mesh, level_base=True):
    """Denoise on welded topology and restore the exact UV and face indexing."""
    from scipy.spatial.transform import Rotation

    xyz, inverse = np.unique(mesh.vertices, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    solid = trimesh.Trimesh(xyz, inverse[mesh.faces], process=False)
    report = {"warnings": []}
    if level_base:
        # Estimate a support plane from down-facing triangles near the base.
        low = solid.triangles_center[:, 1] < solid.bounds[0, 1] + solid.extents[1] * 0.22
        region = low & (solid.face_normals[:, 1] < -0.72)
        weights = solid.area_faces[region]
        coverage = weights.sum() / np.prod(solid.extents[[0, 2]])
        if coverage > 0.16:
            directions = solid.face_normals[region]
            normal = np.average(directions, weights=weights, axis=0)
            if np.linalg.norm(normal) >= 0.94:
                # Suppress bevels and outlier triangles with a robust angular weighting.
                for _ in range(3):
                    similarity = directions @ (normal / np.linalg.norm(normal))
                    normal = np.average(directions, weights=weights / (1.01 - similarity), axis=0)
                normal /= np.linalg.norm(normal)
                axis = np.cross(normal, [0, -1, 0])
                angle = np.arcsin(np.linalg.norm(axis))
                if angle > np.deg2rad(0.5):
                    rotation = Rotation.from_rotvec(axis * angle / np.linalg.norm(axis))
                    solid.vertices = rotation.apply(solid.vertices)
                    report["level_angle"] = round(float(np.degrees(angle)), 1)
            else:
                report["warnings"].append("底面不够平整，已保留原始姿态。")
        else:
            report["warnings"].append("未找到足够大的底面，已保留原始姿态。")
    # Estimate tilt before smoothing so the side wall cannot bias the support normal at a sharp rim.
    trimesh.smoothing.filter_taubin(solid, lamb=0.50, nu=0.515, iterations=12)
    mesh.vertices = solid.vertices[inverse]
    mesh.vertex_normals = solid.vertex_normals[inverse]
    return report


def export(mesh, folder, height_mm, report):
    if not len(mesh.faces) or not np.isfinite(mesh.vertices).all() or mesh.extents.min() <= 0:
        raise ValueError("模型为空或几何无效，请更换参考图。")
    mesh.apply_translation(-mesh.bounds.mean(axis=0))
    mesh.apply_scale(height_mm / mesh.extents[1])
    # Weld UV seams on a separate geometry copy only. Preserve the textured GLB.
    solid = trimesh.Trimesh(mesh.vertices.copy(), mesh.faces.copy(), process=True)
    if solid.is_watertight and solid.volume < 0:
        solid.invert()
    if not solid.is_watertight:
        report["warnings"].append("网格有开口，打印或制造前请检查修复。")
    report.update(
        faces=len(mesh.faces),
        vertices=len(mesh.vertices),
        dimensions=np.round(mesh.extents, 2).tolist(),
        watertight=bool(solid.is_watertight),
    )
    # Z up in STL with coordinates in millimeters. glTF uses Y up and meters.
    solid.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    solid.export(str(folder / "model.stl"))
    mesh.apply_scale(0.001)
    mesh.export(str(folder / "model.glb"), include_normals=True)
    return report
