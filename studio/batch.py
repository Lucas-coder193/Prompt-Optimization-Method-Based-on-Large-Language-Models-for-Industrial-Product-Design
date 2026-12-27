"""A1111 prompt planning, independent of Gradio and GPU state."""

import itertools
import math
import re

from .prompts import optimize, view_prompt


def variations(template, count, creativity, original):
    parts = template.split("::")
    tasks, combine = [], False
    for i, raw in enumerate(parts):
        text = raw.strip() if i == 0 else re.sub(r"^\d+", "", raw).strip()
        if not text:
            continue
        qty = count
        if i + 1 < len(parts):
            match = re.match(r"^\d+", parts[i + 1])
            if match:
                qty = int(match[0])
                combine = True
        if not 1 <= qty <= 16:
            raise ValueError("每段需要 1 至 16 个方案。")
        if "{prompt}" in text and not original.strip():
            raise ValueError("请先在 WebUI 正向提示词中填写产品需求。")
        tasks.append((text.replace("{prompt}", original), qty))
    if not tasks or len(tasks) > 6:
        raise ValueError("请输入 1 至 6 段提示词。")
    if combine and math.prod(qty for _, qty in tasks) > 48:
        raise ValueError("组合超过 48 个方案，请减少分段或数量。")
    answers = [optimize(text, qty, creativity) for text, qty in tasks]
    groups = itertools.product(*answers) if combine else zip(*answers)
    return [", ".join(group) for group in groups]


def plan(subjects, three_views, prefix="", suffix="", baseline=""):
    if not 1 <= len(subjects) <= 48:
        raise ValueError("需要 1 至 48 个非空方案。")
    result = [(baseline, 0)] if baseline else []
    for group, subject in enumerate(subjects, start=int(bool(baseline))):
        text = ", ".join(x.strip(" ,") for x in (prefix, subject, suffix) if x.strip(" ,"))
        if three_views:
            result.extend((view_prompt(text, angle), group) for angle in ("front", "right", "top"))
        else:
            result.append((text, group))
    return result
