"""Optional AUTOMATIC1111 entry point. No WebUI dependencies in the desktop app."""

import copy
from pathlib import Path

import gradio as gr
from modules import scripts, shared
from modules.processing import Processed, fix_seed, process_images

from studio.batch import plan, variations
from studio.prompts import NEGATIVE

TEMPLATES = Path(scripts.basedir()) / "templates"
CREATIVITY = ["严谨设计", "结构合理", "概念草图", "未来幻想"]


class Script(scripts.Script):
    def title(self):
        return "ChatGPT"

    def ui(self, is_img2img):
        choices = {p.stem: p for p in sorted(TEMPLATES.glob("*/*.txt"))}
        default = "工业设计增强提示词"

        def template(name):
            path = choices.get(name)
            if path is None:
                return "{prompt}", False, False
            return (
                path.read_text(encoding="utf-8").strip(),
                path.parent.name == "append",
                "三视图" in name,
            )

        with gr.Row():
            select = gr.Dropdown(label="设计模板", choices=list(choices), value=default)
            style = gr.Dropdown(label="创意程度", choices=CREATIVITY, value=CREATIVITY[1])
        text = gr.Textbox(
            label="设计指令（{prompt} 代表上方正向提示词）", lines=3, value=template(default)[0]
        )
        with gr.Row():
            count = gr.Slider(1, 16, step=1, value=1, label="设计方案数")
            append = gr.Checkbox(label="保留原始设计元素")
        with gr.Row():
            prefix = gr.Textbox(label="前缀")
            suffix = gr.Textbox(label="后缀")
        lock = gr.Checkbox(label="所有方案使用相同种子")
        original = gr.Checkbox(label="同时生成原始提示词作为对照")
        preview = gr.Checkbox(label="只预览提示词，不出图")
        direct = gr.Checkbox(label="直接出图（每行一个方案，不调用 ChatGPT）")
        views = gr.Checkbox(label="同一方案生成正、右、顶视图（同组共用种子）")
        gr.Markdown(
            "使用本机 Codex 的 ChatGPT 登录。只在本地 WebUI 启用。独立建模请启动项目中的 start.bat。"
        )
        select.change(template, inputs=select, outputs=[text, append, views])
        return [text, style, count, append, prefix, suffix, lock, original, preview, direct, views]

    def run(self, p, text, style, count, append, prefix, suffix, lock, original, preview, direct, views):
        source = p.prompt[0] if isinstance(p.prompt, list) else p.prompt
        if direct:
            subjects = [line.strip() for line in text.splitlines() if line.strip()]
        else:
            if getattr(shared.cmd_opts, "webui_is_non_local", True):
                raise ValueError("共享 WebUI 禁用本机 Codex，请使用直接出图模式。")
            subjects = variations(text, int(count), style, source)
        if append and source:
            prefix = f"{source}, {prefix}"
        jobs = plan(subjects, views, prefix, suffix, source if original else "")
        fix_seed(p)
        if preview:
            return Processed(p, [], p.seed, "\n\n".join(prompt for prompt, _ in jobs))

        shared.state.job_count = len(jobs) * p.n_iter
        images, info, positive, negative, seeds, subseeds = [], [], [], [], [], []
        for i, (prompt, group) in enumerate(jobs):
            if shared.state.interrupted or getattr(shared.state, "stopping_generation", False):
                break
            job = copy.copy(p)
            job.do_not_save_grid = True
            job.prompt = prompt
            job.seed = p.seed if lock else p.seed + group * p.batch_size * p.n_iter
            if views and not (i == 0 and original and source):
                neg = p.negative_prompt
                job.negative_prompt = (
                    [f"{v}, {NEGATIVE}" for v in neg] if isinstance(neg, list) else f"{neg}, {NEGATIVE}"
                )
            result = process_images(job)
            start = result.index_of_first_image
            images.extend(result.images[start:])
            info.extend(result.infotexts[start:])
            positive.extend(result.all_prompts)
            negative.extend(result.all_negative_prompts)
            seeds.extend(result.all_seeds)
            subseeds.extend(result.all_subseeds)
        return Processed(
            p,
            images,
            p.seed,
            info[0] if info else "",
            all_prompts=positive,
            all_negative_prompts=negative,
            all_seeds=seeds,
            all_subseeds=subseeds,
            infotexts=info,
        )
