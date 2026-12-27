import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export function viewer(host) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  scene.environment = pmrem.fromScene(room, 0.03).texture;
  room.dispose();
  pmrem.dispose();
  scene.environmentIntensity = 0.75;
  const light = new THREE.DirectionalLight(0xfff6ef, 1.8);
  light.position.set(-4, 6, 4);
  const edge = new THREE.DirectionalLight(0xe4ecff, 2.1);
  edge.position.set(4, 3, -3);
  scene.add(light, edge, new THREE.HemisphereLight(0xffffff, 0xcdd3df, 0.6));
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.001, 200);
  camera.position.set(1.5, 1.25, 4);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minZoom = 0.4;
  controls.maxZoom = 6;
  controls.autoRotateSpeed = 1.5;
  const shadow = document.querySelector("#shadow");
  const dim = document.querySelector("#dimension");
  const viewButtons = document.querySelectorAll("[data-view]");
  let model,
    size,
    wire = false,
    current = "default";

  function draw() {
    renderer.render(scene, camera);
    if (!model) return;
    const factor = (host.clientHeight * camera.zoom) / (camera.top - camera.bottom);
    const base = new THREE.Vector3(0, -size.y / 2, 0).project(camera);
    shadow.hidden = current !== "default" || wire;
    shadow.style.left = (base.x + 1) * 50 + "%";
    shadow.style.top = (1 - base.y) * 50 + "%";
    shadow.style.width = size.x * factor * 1.7 + "px";
    shadow.style.height = size.z * factor * 0.45 + "px";
    dim.hidden = current === "top" || !current || camera.zoom !== 1;
    const height = size.y * factor * (current === "default" ? 0.96 : 1);
    dim.style.top = host.clientHeight * 0.48 - height / 2 + "px";
    dim.style.height = height + "px";
    dim.style.left = host.clientWidth / 2 + Math.max(size.x, size.z) * factor * 0.7 + 44 + "px";
  }

  function resize() {
    const width = host.clientWidth,
      height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height);
    const aspect = width / height;
    const span = size ? Math.max(size.y, size.z, Math.max(size.x, size.z) / aspect) : 1;
    const scale = span * (width < 600 ? 0.81 : 0.76);
    Object.assign(camera, {
      left: -scale * aspect,
      right: scale * aspect,
      top: 0.96 * scale,
      bottom: -1.04 * scale,
    });
    camera.updateProjectionMatrix();
    draw();
  }
  new ResizeObserver(resize).observe(host);
  function setView(view) {
    current = view;
    controls.autoRotate = false;
    document.querySelector("#rotate").classList.remove("active");
    const angles = { default: [1.65, 1.24, 4], front: [0, 0, 4], right: [4, 0, 0], top: [0, 4, 0.00001] };
    controls.target.set(0, 0, 0);
    camera.position.set(...angles[view]);
    camera.zoom = 1;
    controls.update();
    viewButtons.forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    resize();
  }
  controls.addEventListener("change", draw);
  controls.addEventListener("start", () => {
    current = "";
    viewButtons.forEach((b) => b.classList.remove("active"));
  });
  viewButtons.forEach((b) => (b.onclick = () => setView(b.dataset.view)));
  document.querySelector("#reset").onclick = () => setView("default");
  document.querySelector("#rotate").onclick = (e) => {
    controls.autoRotate = !controls.autoRotate;
    e.currentTarget.classList.toggle("active", controls.autoRotate);
    if (controls.autoRotate) {
      current = "";
      viewButtons.forEach((b) => b.classList.remove("active"));
      requestAnimationFrame(animate);
    }
  };
  function animate() {
    if (!controls.autoRotate) return;
    controls.update();
    requestAnimationFrame(animate);
  }
  document.querySelector("#wire").onclick = (e) => {
    wire = !wire;
    e.currentTarget.classList.toggle("active", wire);
    model?.traverse((o) => {
      if (o.isMesh) o.material.wireframe = wire;
    });
    draw();
  };
  document.querySelector("#shot").onclick = () => {
    const a = document.createElement("a");
    a.download = "form-" + (current || "custom") + ".png";
    draw();
    a.href = renderer.domElement.toDataURL();
    a.click();
  };

  return async (url, height) => {
    const { scene: object } = await new GLTFLoader().loadAsync(url);
    if (model) {
      scene.remove(model);
      model.traverse((o) => {
        if (!o.isMesh) return;
        o.geometry.dispose();
        Object.values(o.material).forEach((v) => {
          if (v?.isTexture) v.dispose();
        });
        o.material.dispose();
      });
    }
    model = object;
    model.traverse((o) => {
      if (!o.isMesh) return;
      o.material.wireframe = wire;
      if (o.material.map) {
        o.material.roughness = Math.max(0.48, o.material.roughness);
        o.material.normalScale.multiplyScalar(0.3);
        o.material.envMapIntensity = 0.7;
      } else {
        o.material.metalness = 0.26;
        o.material.roughness = 0.44;
        if (!o.material.vertexColors) o.material.color.set(0xb3c1ce);
      }
    });
    const bounds = new THREE.Box3().setFromObject(model);
    size = bounds.getSize(new THREE.Vector3());
    const scale = 1 / Math.max(...size.toArray());
    model.scale.multiplyScalar(scale);
    size.multiplyScalar(scale);
    scene.add(model);
    dim.firstElementChild.textContent = height + " mm";
    setView("default");
  };
}
