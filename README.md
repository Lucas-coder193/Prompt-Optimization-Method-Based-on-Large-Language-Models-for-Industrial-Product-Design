# 形序 · Form Studio

从中文设计需求生成产品参考图，再把单张照片或三张正交轮廓转换为可旋转、可导出的概念模型。工作台仅在本机运行，原有 AUTOMATIC1111 扩展仍可单独使用。

这是 2024 年大学生创新训练计划《面向工业产品的基于大语言模型的提示词优化生成方法》的独立应用版本。可查看[原插件的历史版本](https://github.com/Lucas-coder193/Prompt-Optimization-Method-Based-on-Large-Language-Models-for-Industrial-Product-Design/tree/089e460ff938adac44df7f5487ca10698b443662)和[早期 3D 工作流](https://github.com/Lucas-coder193/Prompt-Optimization-Method-Based-on-Large-Language-Models-for-Industrial-Product-Design/tree/3D-transform)。

## 保温杯设计对比

设计目标是一只通勤保温杯，搭配哑光橙色铝合金杯身、拉丝银色杯颈、深灰色旋盖和橡胶底座。四个模型使用同一段提示词和随机种子 `42`，各自采用工作台的默认出图参数。点击图片可查看原图。

| SD 1.5 | Z-Image Turbo | FLUX.2 Klein 4B | Ming-Image 0.2 Design |
| :---: | :---: | :---: | :---: |
| [![灰色背景下的银色金属保温杯](images/thermos/sd15.png)](images/thermos/sd15.png) | [![圆顶银盖、细颈的橙色保温杯](images/thermos/z-image.png)](images/thermos/z-image.png) | [![银色杯盖、圆肩的橙色保温杯](images/thermos/flux2.png)](images/thermos/flux2.png) | [![深灰旋盖、银色杯颈和黑色底座的橙色保温杯](images/thermos/ming.png)](images/thermos/ming.png) |
| 512 × 512 · 20 步 | 768 × 768 · 8 步 | 768 × 768 · 4 步 | 1024 × 1024 · 12 步 |

## 用两分钟试一下

1. Windows 已有原整合包时，按下方目录摆放，双击 `start.bat`。默认网址为 [127.0.0.1:8765](http://127.0.0.1:8765/)，端口冲突时以终端显示为准。首次安装前端依赖需要 Node.js 和 npm。
2. 首屏的保温瓶由一张轮廓图生成。拖动旋转，滚轮缩放，右键平移。切换正视、右视、俯视后，相机按钮可保存同一几何体的透明背景投影。
3. 选择「三视图 → 加载支架示例」。检查背板和底板共四个安装孔。切到线框模式可查看实际三角网格。
4. 选择 GLB 或 STL，点击「导出模型」。文件保存在项目的 `exports/` 目录，也可以点击「浏览器下载」。工作区和临时结果随服务结束而清理，请先导出再按 Ctrl+C 关闭。

这两个示例和轮廓建模都不需要显卡、ChatGPT、绘世或 ComfyUI。浏览器预览需要 WebGL 2。

### 只有仓库时

使用 Python 3.10 以上版本和 Node.js。在项目目录执行以下 PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-studio.txt
npm ci --ignore-scripts
.\.venv\Scripts\python.exe start.py
```

macOS / Linux 把 Python 路径改为 `.venv/bin/python`。日常可用 `python start.py --no-browser --port 8765` 指定端口和启动行为。仅基础工作台使用此 Python 环境，GPU 推理在独立子进程中进行。

## 从自己的设计开始

**设计出图**　输入中文需求，例如“一台便携音箱，椭圆铝合金外壳，石墨灰织物面网，顶部一个橙色旋钮”。点击「使用 ChatGPT 优化」后，检查英文描述。也可直接修改英文，不调用任何语言模型。在「出图模型」中选择已就绪的模型，设定角度和种子，点击「生成产品图」。切换模型会保留当前输入，浏览器记住上次选择。点击缩略图可对比本次会话的图片，预览上方标有生成模型、分辨率和种子。点「用于建模」传入图片，也可在建模页拖入现有 PNG、JPEG、WebP。

**图片建模**　默认优先使用 PNG 透明度。纯色底图可调背景容差并检查轮廓。渐变、桌面或强阴影建议先点「智能抠图」，检查细小部件是否保留。单图 AI 默认对不透明图自动抠图。输入限每张 6 MB、1600 万像素。

| 方式 | 适用输入 | 输出与限制 |
| --- | --- | --- |
| 单图 AI | 一件完整产品的斜视图 | SF3D 推断纹理和几何，在合并 UV 接缝的网格上平滑，再映射回原 UV。平底产品可自动校平。不可见面和深度仍是估计。 |
| 旋转体 | 瓶、罐、旋钮的直立正面图 | 按每行外轮廓半径生成封闭实体，保留分段配色。忽略把手、文字、偏心细节和内腔。 |
| 三视图 | 同一产品的正、右、顶三张独立正交轮廓 | 用三个方向的轮廓相交得到体素，再提取表面。能保留投影可见的通孔，无法推断被遮挡的凹陷。 |

**三视图对齐**　右视图里产品正面朝左，俯视图里产品正面朝下。去掉尺寸线、阴影和文字，不要把拼版直接交给单图模型。程序按主体外接框对齐，从侧面与顶部的比例估算深度。界面的覆盖率表示体素重投影保留了多少输入前景。覆盖率低于 90% 或两次深度估算相差超过 15% 时显示提醒。100% 仅表示轮廓相容。若要严格对应的三张参考图，先建模，再从同一模型切换视角导出。

**尺寸**　目标高度是用户给定的标定值，所有轴按同一倍率缩放。GLB 使用米、Y 向上，保留贴图或顶点颜色。STL 使用毫米数值、Z 向上，仅保留几何。网格封闭检测无法验证壁厚、公差、内腔、承载或可制造性，工程使用前需要校核。

## 可选的本地模型与账号

### 提示词优化

安装支持 `codex exec` 的 Codex CLI，在终端运行 `codex login` 并选择 ChatGPT 登录，已有登录可用 `codex login status` 检查。Windows 启动器也会查找本机 Codex 桌面应用的 CLI。若找不到，可将环境变量 `FORM_CODEX` 设为可执行文件的完整路径。

- 工作台由用户点击发起调用，只传递文字需求。调用使用临时目录、只读沙箱和结构化输出，关闭命令执行、插件、子代理和网页搜索。程序不读写账号令牌，也不会回退到按量计费的 API 密钥。
- 使用受当前 ChatGPT 套餐与 Codex 可用额度限制。请参阅 [Plus 说明](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus)、[官方登录方式](https://developers.openai.com/codex/auth/)与 [Codex 结构化输出](https://developers.openai.com/codex/noninteractive/)。已验证的本机 CLI 版本为 0.180.0-alpha.5.1，旧 CLI 可能缺少部分参数。
- 工作台是单人本地工具。不要公网转发、共享本机登录或把密钥放进代码。出图、抠图与建模的图片处理在本地完成。

### 四个可切换的出图模型

工作台目前提供单张产品图的文生图流程，沿用原有的视角和白色背景提示。四个选项均可独立使用。提示词和种子相同也可能产生截然不同的构图。FLUX.2 的多参考图编辑尚未接入。

| 选择 | 运行配置 | 单独安装权重 |
| --- | --- | --- |
| SD 1.5 | 本地单文件检查点，512 × 512，20 步 | 复用整合包 |
| [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) | INT8，768 × 768，8 步 | 12.17 GB |
| [FLUX.2 Klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) | FP8，768 × 768，4 步 | 10.04 GB |
| [Ming-Image 0.2 Design](https://huggingface.co/inclusionAI/Ming-Image-0.2-Design) | INT8，1024 × 1024，12 步 | 19.24 GB |

安装新模型需要 Git、Windows 下原 SF3D 整合包的 Python 3.12 及其 CUDA 依赖。脚本将指定版本的 [ComfyUI](https://github.com/Comfy-Org/ComfyUI/tree/3640a9fa3db75e9cfc47a5f6f80e20f0ed6008ed) 和推理依赖安装到 `.studio/engine/`，不会改写原整合包。大模型会按文本编码、采样、图片解码三个阶段依次加载，8 GB 显存机器也需留足系统内存和虚拟内存。Ming 的文本编码器单独约 12.8 GB。工作台用只读映射按需加载 Ming 的文本编码器与主模型。在 CUDA 12 环境下，Ming 仍使用 INT8 权重，注意力计算交给 PyTorch。

双击 `setup-models.bat` 安装全部新增模型，或按需运行以下任意一条命令。Z-Image 和 FLUX.2 共享 5.63 GB 的 Qwen3 文本编码器，三个模型的权重合计约 35.82 GB，建议预留至少 40 GB 磁盘空间。

```powershell
.\setup-models.bat z-image
.\setup-models.bat flux2
.\setup-models.bat ming
.\setup-models.bat all --check
.\setup-models.bat z-image --check --test
```

- 默认从 ModelScope 下载，追加 `--source huggingface` 可切换来源。文件名、仓库、大小、SHA-256 见 [权重清单](studio/weights.json)。采用 Comfy-Org 拆分权重与 Black Forest Labs 发布的 Klein FP8 权重。请遵守各自模型许可。
- 下载目录默认为 `.studio/weights/`，可在安装和启动前将 `FORM_WEIGHTS` 设为同一个独立目录。安装中断后再次运行相同命令可续传。分段写入的文件在校验通过后才改名为 `.safetensors`。
- `--check` 检查引擎和文件哈希，不下载权重。追加 `--test` 会实际调用本机 GPU 出图，结果保存到 `.studio/checks/<模型编号>/render.png`。请在工作台空闲时测试。
- 界面检测权重大小和引擎标记，自动更新未就绪模型的进度。缺少文件时禁用所选模型的生成按钮，不会代用其他模型。安装脚本、命令和选项仅适用于独立工作台。

### 复用原整合包

```text
工作目录/
├── 本仓库/                        # start.bat、start.py 所在处
└── SD_Program/
    ├── sd-webui-aki-v4.9.1/
    │   ├── python/python.exe      # Windows 可用作工作台运行环境
    │   └── models/Stable-diffusion/*.safetensors
    └── SF3D/
        ├── python_embeded/python.exe
        ├── ComfyUI/
        │   └── custom_nodes/stable-fast-3d/
        └── HuggingFaceHub/
```

不需要启动两个原网页。程序直接使用 ComfyUI 的本地 Python 模块和 SF3D 模型接口。启动器优先选择项目的 `.venv`，其次是绘世自带 Python，最后是系统 Python。

| 可选环境变量 | 作用 |
| --- | --- |
| `FORM_PACK` | 指向 `SD_Program`，默认查找仓库同级目录 |
| `FORM_SF3D` | 指向包含 ComfyUI 的 SF3D 整合包目录 |
| `FORM_PYTHON` | 推理环境的 Python 可执行文件，需装有对应的 PyTorch 和模型依赖 |
| `FORM_CHECKPOINT` | 受信任的本地 SD 1.5 单文件 `.safetensors`。默认按名称取绘世或 ComfyUI 检查点目录中的首个文件 |
| `HF_HUB_CACHE` | 指向现有模型缓存，默认是 SF3D 目录内的 HuggingFaceHub |

独立安装 GPU 后端需自行准备 [ComfyUI](https://github.com/Comfy-Org/ComfyUI)、[Stable Fast 3D](https://github.com/Stability-AI/stable-fast-3d) 的 Python 依赖、纹理烘焙与 UV 扩展，以及有权使用的模型。把 SF3D 代码放到上图的节点路径。推理进程以离线模式读取 Hugging Face 缓存，需要 SF3D、DINOv2 Large 和对应的 OpenCLIP 权重。初次使用智能抠图时，`rembg` 可下载 U²-Net 权重到本机缓存。仓库不分发这些模型和整合包，各自的许可条件仍然适用。

四个模型均已在 RTX 4070 Laptop 8 GB、16 GB 内存、PyTorch 2.5.1 + CUDA 12.4 环境下实际出图。SD 1.5 使用 512 × 512、20 步、DPM++ 2M、Karras、CFG 6。每次推理结束释放子进程，降低常驻显存开销，代价是需要重新加载模型。显存或内存不足时先关闭其他占用资源的程序。使用单图 AI 建模时还可将纹理调到 512。指示灯仅代表检测到登录或相关文件。

## 兼容原 Stable Diffusion WebUI

把本仓库放在 `extensions` 下，重启 WebUI，在文生图或图生图脚本中选择 ChatGPT。只用插件时不需要安装工作台依赖。保留了模板、前后缀、原文对照、提示词预览和逐行直接出图。直接出图不要求登录。公开监听或共享的 WebUI 禁用本机 Codex 调用。

- `{prompt}` 引用 WebUI 正向提示词。每个设计方案只生成一次主体描述，三视图按正、右、顶顺序套用角度并共用同组种子。种子相同无法保证独立扩散结果具有相同几何。
- `shape::color` 将相应方案逐项配对，`shape::4 color::3` 组合为 12 个方案。最多 6 段，每段最多 16 个，最多组合 48 个方案。
- 不再使用旧插件的 API Key 设置。原扩展来自 [Tore Lervik 的 ChatGPT Utilities](https://github.com/hallatore/stable-diffusion-webui-chatgpt-utilities)，保留 [MIT 许可](LICENSE)。

## 测试

```powershell
npm ci --ignore-scripts
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖三视图方向、通孔示例、旋转体、底面校正、GLB/STL 单位和保存、输入校验、同源限制、提示词分组与模拟登录、模型路由、权重缺失和断点续传。单元测试不下载权重，也不调用外部模型。
