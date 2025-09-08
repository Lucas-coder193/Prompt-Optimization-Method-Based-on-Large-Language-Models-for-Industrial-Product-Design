import copy
import os
import openai

import modules.scripts as scripts
import gradio as gr
from modules import images, shared, script_callbacks
from modules.processing import Processed, process_images
from modules.shared import state
import modules.sd_samplers
from scripts.chatgpt_answers import get_chatgpt_answers
from scripts.chatgpt_utils import retry_query_chatgpt
from scripts.template_utils import get_templates

script_dir = scripts.basedir()

def on_ui_settings():
    section = ('chatgpt_utilities', "ChatGPT Utilities")
    shared.opts.add_option("chatgpt_utilities_api_key", shared.OptionInfo("", "OpenAI API Key", section=section))

script_callbacks.on_ui_settings(on_ui_settings)

# 新增: 进入注册一个 gradio blocks 页面，保证 ChatGPT 功能能首次显示

def on_ui_tabs():
    with gr.Blocks() as demo:
        gr.Markdown("## 🤖 ChatGPT Utilities Quick Panel")
        with gr.Row():
            prompt_box = gr.Textbox(label="ChatGPT Prompt", placeholder="Enter your prompt here", lines=4)
            out_box = gr.Textbox(label="Response", interactive=False, lines=4)

        def _dummy_respond(text):
            return f"[模拟响应] 你输入了：{text}"

        prompt_box.change(_dummy_respond, inputs=prompt_box, outputs=out_box)

    return [(demo, "ChatGPT面板", "chatgpt_quick_ui")]

script_callbacks.on_ui_tabs(on_ui_tabs)

class Script(scripts.Script):
    def title(self):
        return "ChatGPT"

    def ui(self, is_img2img):
        try:
            templates = get_templates(os.path.join(script_dir, "templates"))
        except Exception as e:
            print(f"[ChatGPT Utilities] Failed to load templates: {e}")
            templates = []

        with gr.Row():
            templates_dropdown = gr.Dropdown(
                label="设计模板类型",
                choices=[t[0] for t in templates] if templates else ["未发现模板"],
                value=0,
                type="index",
                elem_id="chatgpt_template_dropdown"
            )
            precision_dropdown = gr.Dropdown(
                label="创意程度",
                choices=["严谨设计", "结构合理", "概念草图", "未来幻想"],
                value=2,
                type="index",
            )

        chatgpt_prompt = gr.Textbox(label="设计提示词输入区", placeholder="例如：为年轻用户设计一款可穿戴设备", lines=4)

        with gr.Row():
            chatgpt_batch_count = gr.Number(value=4, label="生成提示数量")
            chatgpt_append_to_prompt = gr.Checkbox(label="保留原始设计元素", value=False)

        with gr.Row():
            chatgpt_prepend_prompt = gr.Textbox(label="前缀（如产品类型）", lines=1)
            chatgpt_append_prompt = gr.Textbox(label="后缀（如设计风格）", lines=1)

        with gr.Row():
            chatgpt_no_iterate_seed = gr.Checkbox(label="保持设计一致性（不变更随机种子）", value=False)
            chatgpt_generate_original_prompt = gr.Checkbox(label="也包含原始设计提示", value=False)

        with gr.Row():
            chatgpt_generate_debug_prompt = gr.Checkbox(label="仅生成提示词，不进行出图", value=False)
            chatgpt_just_run_prompts = gr.Checkbox(label="使用下方每行一个提示词生成", value=False)
            chatgpt_generate_three_views = gr.Checkbox(label="为每个产品生成三视图（前/侧/顶视图）", value=False)

        with gr.Row():
            gr.HTML(
                '<a href="https://github.com/hallatore/stable-diffusion-webui-chatgpt-utilities" target="_blank" style="text-decoration: underline;">使用说明与范例</a>')

        def apply_template(dropdown_value, prompt, append_to_prompt):
            if not isinstance(dropdown_value, int):
                return prompt, append_to_prompt

            if not templates:
                return prompt, append_to_prompt

            file_path = templates[dropdown_value][1]
            dir_name = os.path.basename(os.path.dirname(file_path))

            try:
                with open(file_path, 'r', encoding='utf-8') as file:
                    template_text = file.read()
            except Exception as e:
                print(f"[ChatGPT Utilities] Failed to read template file: {e}")
                return prompt, append_to_prompt

            return template_text, dir_name.lower() == "append"

        templates_dropdown.change(
            apply_template,
            inputs=[templates_dropdown, chatgpt_prompt, chatgpt_append_to_prompt],
            outputs=[chatgpt_prompt, chatgpt_append_to_prompt]
        )

        if templates:
            init_prompt, init_append = apply_template(0, "", False)
            chatgpt_prompt.value = init_prompt
            chatgpt_append_to_prompt.value = init_append

        return [
            chatgpt_prompt,
            precision_dropdown,
            chatgpt_batch_count,
            chatgpt_append_to_prompt,
            chatgpt_prepend_prompt,
            chatgpt_append_prompt,
            chatgpt_no_iterate_seed,
            chatgpt_generate_original_prompt,
            chatgpt_generate_debug_prompt,
            chatgpt_just_run_prompts,
            chatgpt_generate_three_views
        ]

    def run(
            self,
            p,
            chatgpt_prompt,
            precision_dropdown,
            chatgpt_batch_count,
            chatgpt_append_to_prompt,
            chatgpt_prepend_prompt,
            chatgpt_append_prompt,
            chatgpt_no_iterate_seed,
            chatgpt_generate_original_prompt,
            chatgpt_generate_debug_prompt,
            chatgpt_just_run_prompts,
            chatgpt_generate_three_views
    ):
        modules.processing.fix_seed(p)

        openai.api_key = shared.opts.data.get("chatgpt_utilities_api_key", "")

        if openai.api_key == "":
            raise Exception("OpenAI API Key is not set. Please set it in the settings menu.")

        if (chatgpt_prompt == ""):
            raise Exception("ChatGPT prompt is empty.")

        if (chatgpt_batch_count < 1):
            raise Exception("ChatGPT batch count needs to be 1 or higher.")

        temperature = 1.0
        if (precision_dropdown == 0):
            temperature = 0.5
        elif (precision_dropdown == 1):
            temperature = 1.0
        elif (precision_dropdown == 2):
            temperature = 1.25
        elif (precision_dropdown == 3):
            temperature = 1.5

        original_prompt = p.prompt[0] if type(p.prompt) == list else p.prompt
        prompts = []

        if (chatgpt_just_run_prompts):
            for prompt in chatgpt_prompt.splitlines():
                prompts.append([prompt, prompt])
        else:
            chatgpt_answers = get_chatgpt_answers(chatgpt_prompt, int(chatgpt_batch_count), temperature, original_prompt)
            chatgpt_prefix = ""

            if len(original_prompt) > 0:
                if chatgpt_generate_original_prompt:
                    prompts.append(["", original_prompt])

                if chatgpt_append_to_prompt:
                    chatgpt_prefix = f"{original_prompt}, "

            if chatgpt_generate_three_views:
                # 如果启用了三视图生成，确保每个产品生成3个视图的提示词
                for i, answer in enumerate(chatgpt_answers):
                    # 为每个设计产品创建前视图、侧视图和顶视图的提示词
                    # 前视图
                    front_prompt = f"{chatgpt_prefix}{chatgpt_prepend_prompt}front view, technical drawing of {answer}, detailed engineering diagram with dimensions{chatgpt_append_prompt}"
                    prompts.append([answer + " (前视图)", front_prompt])
                    
                    # 侧视图
                    side_prompt = f"{chatgpt_prefix}{chatgpt_prepend_prompt}side view, technical drawing of {answer}, detailed engineering diagram with dimensions{chatgpt_append_prompt}"
                    prompts.append([answer + " (侧视图)", side_prompt])
                    
                    # 顶视图
                    top_prompt = f"{chatgpt_prefix}{chatgpt_prepend_prompt}top view, technical drawing of {answer}, detailed engineering diagram with dimensions{chatgpt_append_prompt}"
                    prompts.append([answer + " (顶视图)", top_prompt])
            else:
                # 标准提示词生成逻辑
                for answer in chatgpt_answers:
                    prompts.append([answer, f"{chatgpt_prefix}{chatgpt_prepend_prompt}{answer}{chatgpt_append_prompt}"])

            print(f"Prompts:\r\n" + "\r\n".join([p[1] for p in prompts]) + "\r\n")

            if (chatgpt_generate_debug_prompt):
                raise Exception("DEBUG - Stopped before image generation.\r\n\r\n" + "\r\n".join([p[1] for p in prompts]))

        p.do_not_save_grid = True
        state.job_count = 0
        permutations = 0
        state.job_count += len(prompts) * p.n_iter
        permutations += len(prompts)

        print(f"Creating {permutations} image permutations")
        image_results = []
        all_prompts = []
        infotexts = []
        current_seed = p.seed

        for prompt in prompts:
            copy_p = copy.copy(p)
            copy_p.prompt = prompt[1]
            copy_p.seed = current_seed

            if not chatgpt_no_iterate_seed:
                current_seed += 1

            proc = process_images(copy_p)
            temp_grid = images.image_grid(proc.images, p.batch_size)
            image_results.append(temp_grid)

            all_prompts += proc.all_prompts
            infotexts += proc.infotexts

        if (len(prompts) > 1):
            grid = images.image_grid(image_results, p.batch_size)
            infotexts.insert(0, infotexts[0])
            image_results.insert(0, grid)
            images.save_image(grid, p.outpath_grids, "grid", grid=True, p=p)

        return Processed(p, image_results, p.seed, "", all_prompts=all_prompts, infotexts=infotexts)
