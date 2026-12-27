import { viewer } from "./viewer.js";

const $ = (id) => document.getElementById(id);
const all = (selector) => [...document.querySelectorAll(selector)];
const icons = {
  pen: "M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4M4 4h5M6.5 1.5v5",
  box: "M12 2 2.8 7.2v9.6L12 22l9.2-5.2V7.2zM3 7.3l9 5 9-5M12 12.3V22M7.5 4.7l9 5",
  lathe: "M12 2v20M7 4h10M8 4v4L5 16h14l-3-8V4M5 16c-7 4 9 6 15 2M20 15l1 3-3 1",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  spark: "M10 3l2.5 7L19 12l-6.5 2L10 21l-2.5-7L1 12l6.5-2zM19 1v6M16 4h6M19 17v5M16.5 19.5h5",
  image: "M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M16 8h1v1h-1z",
  upload: "M12 16V3m-5 5 5-5 5 5M3 15v5h18v-5",
  cut: "M4 20 18 6l-3-3L1 17zM11 7l3 3M19 12v7M15.5 15.5h7M5 2v5M2.5 4.5h5",
  play: "M6 3v18l15-9z",
  fit: "M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6",
  wire: "M12 2 2 8l4 12h12l4-12zM2 8h20L6 20l6-18 6 18z",
  camera: "M3 6h5l2-3h4l2 3h5v14H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  download: "M12 3v12m-5-5 5 5 5-5M3 16v5h18v-5",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3M12 17h.01",
  close: "M5 5l14 14M19 5 5 19",
  dice: "M3 3h18v18H3zM7 7h.5M12 12h.5M16.5 17h.5",
};
all("[data-icon]").forEach((el) =>
  el.insertAdjacentHTML(
    "afterbegin",
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
      icons[el.dataset.icon] +
      '"/></svg>',
  ),
);

const sources = { front: "/example", right: "", top: "" };
let mode = "lathe",
  slot,
  original = "",
  result,
  showModel;
const modes = {
  lathe: ["旋转体", "适合瓶罐、旋钮等轴对称产品。上传直立正面图，绕中心轴生成实体。"],
  sf3d: ["单图 AI", "使用本地 SF3D 生成带纹理模型。请上传完整的斜视图，复杂背景建议先智能抠图。"],
  hull: ["三视图", "使用三张独立正交轮廓。右视图中正面朝左，俯视图中正面朝下。请去除标注和背景。"],
};
function error(msg) {
  $("error").hidden = false;
  $("error").textContent = msg;
  $("error").scrollIntoView({ block: "nearest" });
}
async function task(message, fn) {
  if (!$("busy").hidden) return;
  $("error").hidden = true;
  $("busy").hidden = false;
  $("busy").querySelector("b").textContent = message;
  const start = Date.now(),
    tick = () =>
      ($("busy").querySelector("time").textContent = Math.round((Date.now() - start) / 1000) + " s");
  tick();
  const timer = setInterval(tick, 1000);
  $("design").inert = $("build").inert = true;
  try {
    await fn();
  } catch (e) {
    error(e.message || "操作失败，请检查本地服务。");
  } finally {
    clearInterval(timer);
    $("busy").hidden = true;
    $("design").inert = $("build").inert = false;
  }
}
async function post(url, body) {
  const res = await fetch("/" + url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Form-Studio": "1" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "请检查图片、提示词和参数范围。");
  return data;
}
function tab(name) {
  all("[data-tab]").forEach((el) => {
    el.classList.toggle("active", el.dataset.tab === name);
    $(el.dataset.tab).hidden = el.dataset.tab !== name;
  });
  $("error").hidden = $("imageView").hidden = true;
}
all("[data-tab]").forEach((b) => (b.onclick = () => tab(b.dataset.tab)));
function inputs() {
  const multi = mode === "hull";
  $("sample").textContent = multi ? "加载支架示例" : "加载瓶子示例";
  $("sample").hidden = mode === "sf3d";
  $("density").hidden = mode === "sf3d";
  $("bake").hidden = $("support").hidden = $("smart").hidden = mode !== "sf3d";
  $("cutout").hidden = multi;
  $("undo").hidden = !original;
  $("about").textContent = modes[mode][1];
  all("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  all(".drop").forEach((b) => {
    const id = b.dataset.slot,
      src = sources[id],
      img = b.querySelector("img");
    b.hidden = !multi && id !== "front";
    img.hidden = !src;
    if (src) img.src = src;
    const label = b.querySelector("span");
    label.hidden = !multi && !!src;
    label.textContent = multi ? { front: "正面", right: "右侧", top: "顶部" }[id] : "点击或拖入图片";
  });
}
all("[data-mode]").forEach(
  (b) =>
    (b.onclick = () => {
      mode = b.dataset.mode;
      inputs();
    }),
);
function choose(id) {
  slot = id;
  $("file").click();
}
function upload(id, file) {
  if (!file) return;
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 6 * 1024 * 1024)
    return error("请上传单张不超过 6 MB 的 PNG、JPEG 或 WebP。");
  const reader = new FileReader();
  reader.onload = () => {
    if (id === "front") original = "";
    sources[id] = reader.result;
    $("error").hidden = true;
    inputs();
  };
  reader.readAsDataURL(file);
}
all(".drop").forEach((b) => {
  b.onclick = () => choose(b.dataset.slot);
  b.ondragover = (e) => {
    e.preventDefault();
    b.classList.add("over");
  };
  b.ondragleave = () => b.classList.remove("over");
  b.ondrop = (e) => {
    e.preventDefault();
    b.classList.remove("over");
    upload(b.dataset.slot, e.dataTransfer.files[0]);
  };
});
$("file").onchange = (e) => {
  upload(slot, e.target.files[0]);
  e.target.value = "";
};
$("upload").onclick = () => choose("front");
$("undo").onclick = () => {
  sources.front = original;
  original = "";
  inputs();
};
$("threshold").oninput = () => ($("level").value = $("threshold").value);
function preview(url, isMask = false, info = null) {
  $("imageInfo").hidden = !info;
  $("imageInfo").textContent = info ? info.caption : "";
  $("saveImg").download = info ? `Form-${info.model}-${info.seed}.png` : "object.png";
  $("imageView").hidden = false;
  $("imageView").querySelector("img").src = url;
  $("saveImg").href = url;
  $("useImg").hidden = isMask;
}
$("back").onclick = () => ($("imageView").hidden = true);
$("useImg").onclick = () => {
  sources.front = $("imageView").querySelector("img").getAttribute("src");
  original = "";
  mode = "sf3d";
  tab("build");
  inputs();
};
for (const id of ["mask", "cutout"]) {
  $(id).onclick = () =>
    task("正在提取主体", async () => {
      const data = await post("cutout", {
        front: id === "cutout" && original ? original : sources.front,
        threshold: +$("threshold").value,
        segment: id === "cutout",
      });
      if (id === "cutout") {
        original ||= sources.front;
        sources.front = data.url;
        inputs();
      }
      preview(data.url, true);
    });
}
$("optimize").onclick = () =>
  task("ChatGPT 正在优化提示词", async () => {
    $("prompt").value = (await post("optimize", { text: $("brief").value })).prompt;
  });
$("rand").onclick = () => ($("seed").value = crypto.getRandomValues(new Uint32Array(1))[0]);
let imageModels = [];
const selector = $("imageModel");
function selectedModel() {
  return imageModels.find((item) => item.id === selector.value);
}
function updateModel() {
  const item = selectedModel();
  if (!item) return;
  $("sd").textContent = item.name;
  $("sd").classList.toggle("ready", item.ready);
  $("sd").title = item.detail || "本机已就绪";
  $("render").disabled = !item.ready;
  $("checkpoint").textContent = item.detail;
  $("checkpoint").hidden = !item.detail;
  $("spec").textContent = `${item.size} × ${item.size} · ${item.steps} 步`;
}
selector.onchange = () => {
  updateModel();
  $("error").hidden = true;
  localStorage.setItem("form.imageModel", selector.value);
};
async function loadModels() {
  try {
    const response = await fetch("/models");
    if (!response.ok) throw new Error();
    const items = await response.json();
    if (JSON.stringify(items) !== JSON.stringify(imageModels)) {
      const previous = selector.value || localStorage.getItem("form.imageModel");
      imageModels = items;
      for (const [i, item] of items.entries()) {
        const option = selector.options[i] || selector.appendChild(document.createElement("option"));
        const status = item.ready
          ? "可用"
          : item.progress > 0 && item.progress < 100
            ? `权重 ${item.progress}%`
            : item.pending
              ? "准备中"
              : "待安装";
        option.value = item.id;
        option.textContent = `${item.name}　·　${status}`;
      }
      selector.value =
        items.find((item) => item.id === previous)?.id ?? items.find((item) => item.ready)?.id ?? "sd15";
      selector.disabled = false;
      updateModel();
    }
  } catch {
    $("checkpoint").hidden = false;
    $("checkpoint").textContent = "检测模型失败，稍后自动重试。";
    imageModels = [];
    selector.disabled = $("render").disabled = true;
  }
  if (!imageModels.length || imageModels.some((item) => !item.ready)) setTimeout(loadModels, 8000);
}
$("render").onclick = () =>
  task(`${selectedModel().name} 正在出图`, async () => {
    const model = selectedModel();
    const data = await post("render", {
      model: model.id,
      text: $("prompt").value,
      view: $("angle").value,
      seed: +$("seed").value,
    });
    data.caption = `${model.name}　·　${model.size} × ${model.size}　·　种子 ${data.seed}`;
    preview(data.url, false, data);
    const button = document.createElement("button"),
      img = new Image();
    img.src = data.url;
    img.alt = data.prompt;
    button.append(img);
    button.title = data.caption + "\n" + data.prompt;
    button.setAttribute("aria-label", data.caption);
    button.onclick = () => preview(data.url, false, data);
    $("renders").prepend(button);
  });
function download() {
  if (!result) return;
  const file = "model." + $("format").value.toLowerCase();
  $("copy").href = result.url + "." + $("format").value.toLowerCase() + "?save=true";
  $("copy").download = file;
  $("saved").hidden = true;
}
$("format").onchange = download;
$("hideSaved").onclick = () => ($("saved").hidden = true);
$("download").onclick = () =>
  task("正在保存", async () => {
    if (!result) return;
    $("format").disabled = true;
    try {
      const suffix = $("format").value.toLowerCase();
      const data = await post("save/" + result.id + "/" + suffix, {});
      $("saved").querySelector("span").textContent = "已保存到项目目录　exports/" + data.file;
    } catch (e) {
      $("saved").querySelector("span").textContent = e.message;
    } finally {
      $("format").disabled = false;
      $("saved").hidden = false;
    }
  });
async function generate() {
  const bracket = mode === "hull" && Object.entries(sources).every(([k, v]) => v === "/example/" + k);
  const isSample = bracket || (sources.front === "/example" && mode === "lathe");
  $("imageView").hidden = true;
  const views = mode === "hull" ? sources : { front: sources.front };
  const data = await post("model", {
    ...views,
    method: mode,
    segment: mode === "sf3d" && $("autosplit").checked,
    level_base: $("levelBase").checked,
    height: +$("height").value,
    resolution: +$("resolution").value,
    threshold: +$("threshold").value,
    texture: +$("texture").value,
  });
  result = data;
  download();
  $("modelLabel").textContent = bracket
    ? "SAMPLE  /  02"
    : isSample
      ? "SAMPLE  /  01"
      : "FORM  /  " + mode.toUpperCase();
  $("title").textContent = bracket ? "安装支架" : isSample ? "随行保温瓶" : "产品模型";
  $("subtitle").textContent = modes[mode][0] + (isSample ? " · 示例模型" : " · 本地生成");
  $("faces").textContent = data.faces.toLocaleString("en-US");
  $("dims").textContent = data.dimensions.join(" × ") + " mm";
  $("check").classList.toggle("ready", data.watertight);
  $("check").textContent = data.watertight ? "已封闭" : "有开口";
  const info = data.warnings.slice();
  if (data.level_angle) info.unshift("底面已校平 " + data.level_angle + "°");
  if (data.coverage)
    info.unshift(
      "轮廓覆盖率　" +
        Object.entries(data.coverage)
          .map(([view, ratio]) => view + " " + (100 * ratio).toFixed(1) + "%")
          .join("　"),
    );
  $("report").hidden = !info.length;
  $("report").textContent = info.join("　");
  try {
    if (!showModel) showModel = viewer($("viewport"));
    await showModel(data.url + ".glb", data.dimensions[1]);
  } catch {
    $("viewport").hidden = $("shadow").hidden = $("dimension").hidden = true;
    throw new Error("模型已生成，可直接导出。预览失败，请使用启用 WebGL 2 的浏览器。");
  }
  $("viewport").hidden = false;
}
$("generate").onclick = () => task("正在重建模型", generate);
$("sample").onclick = () => {
  original = "";
  if (mode === "hull") {
    Object.keys(sources).forEach((id) => (sources[id] = "/example/" + id));
    $("height").value = 90;
  } else {
    sources.front = "/example";
    mode = "lathe";
    $("height").value = 203;
  }
  inputs();
  task("正在加载示例", generate);
};
$("help").onclick = () => $("manual").showModal();
$("close").onclick = () => $("manual").close();
loadModels();
fetch("/status")
  .then((r) => r.json())
  .then((data) => {
    for (const id of ["codex", "sf3d"]) {
      $(id).classList.toggle("ready", !!data[id]);
      $(id).title = data[id] ? "已检测到" : "未检测到，请查看使用指南和 README";
    }
  })
  .catch(() => error("无法检测运行环境。"));
inputs();
task("正在加载示例", generate);
