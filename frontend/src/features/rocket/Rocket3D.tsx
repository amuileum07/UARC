import { t } from "../../lib/i18n";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { cadAngles } from "../../lib/cadMesh";
import { addRocketMeshes, disposeGroup } from "../../lib/rocketMeshes";
import type { GeometryGuide } from "../../lib/geometry";
import { reportFrontendError } from "../../lib/diagnostics";
import type { DesignReport, RocketDesign } from "../../lib/types";
import { createWebGL2Canvas } from "../../lib/webgl";

/** Keep the viewing direction and move back until the whole box is visible. */
function frameBox(
  camera: THREE.PerspectiveCamera,
  controls: OrbitControls,
  box: THREE.Box3,
  element: HTMLElement | null,
) {
  const center = box.getCenter(new THREE.Vector3());
  const back = camera.position.clone().sub(controls.target).normalize();
  const right = camera.up.clone().cross(back).normalize();
  const up = back.clone().cross(right);
  const rise = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const aspect =
    element?.clientWidth && element.clientHeight
      ? element.clientWidth / element.clientHeight
      : camera.aspect;
  let distance = 0;
  for (let corner = 0; corner < 8; corner++) {
    const point = new THREE.Vector3(
      corner & 1 ? box.max.x : box.min.x,
      corner & 2 ? box.max.y : box.min.y,
      corner & 4 ? box.max.z : box.min.z,
    ).sub(center);
    distance = Math.max(
      distance,
      point.dot(back) + Math.abs(point.dot(up)) / rise,
      point.dot(back) + Math.abs(point.dot(right)) / (rise * aspect),
    );
  }
  distance *= 1.15;
  camera.near = distance / 1000;
  camera.far = distance * 1000;
  camera.updateProjectionMatrix();
  controls.target.copy(center);
  camera.position.copy(center).addScaledVector(back, distance);
  controls.update();
}

export function Rocket3D({
  design,
  report,
  interior,
  fit,
  selection,
  tool,
  commit,
  select,
  guide,
  fallback,
}: {
  design: RocketDesign;
  report: DesignReport;
  interior: boolean;
  /** Changes when the user asks to see the whole design again. */
  fit: number;
  selection: string;
  tool: "orbit" | "translate" | "rotate";
  commit: (
    id: string,
    change:
      | { position: number; offset_m: [number, number] }
      | { rotation_deg: [number, number, number] },
  ) => void;
  select: (id: string) => void;
  guide: GeometryGuide | null;
  fallback: (message: string) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const engine = useRef<{
    scene: THREE.Scene;
    group: THREE.Group;
    guides: THREE.Group;
    canvas: HTMLCanvasElement;
    camera: THREE.PerspectiveCamera;
    transform: TransformControls;
    controls: OrbitControls;
    render: () => void;
  } | null>(null);
  const framed = useRef("");
  const callbacks = useRef({ select, fallback, commit });
  callbacks.current = { select, fallback, commit };
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    let renderer: THREE.WebGLRenderer;
    let context: WebGL2RenderingContext | undefined;
    try {
      const gpu = createWebGL2Canvas();
      context = gpu.context;
      renderer = new THREE.WebGLRenderer({
        canvas: gpu.canvas,
        context,
        alpha: true,
      });
    } catch (error) {
      reportFrontendError("renderer", error, "Rocket3D initialization");
      context?.getExtension("WEBGL_lose_context")?.loseContext();
      callbacks.current.fallback(String(error));
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    element.append(renderer.domElement);
    const scene = new THREE.Scene();
    const group = new THREE.Group();
    scene.add(group);
    const guides = new THREE.Group();
    guides.renderOrder = 1000;
    scene.add(guides);
    const camera = new THREE.PerspectiveCamera(35, 1, 0.001, 1000);
    camera.position.set(1.1, 0.7, 1.4);
    const transform = new TransformControls(camera, renderer.domElement);
    transform.setSize(0.65);
    scene.add(transform.getHelper());
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, 0.4, 0);
    const render = () => {
      if (element.clientWidth && element.clientHeight) {
        renderer.render(scene, camera);
        renderer.domElement.dataset.rendered = "true";
      }
    };
    controls.addEventListener("change", render);
    transform.addEventListener("change", render);
    transform.addEventListener("dragging-changed", (event) => {
      controls.enabled = !event.value;
    });
    let moved = false;
    transform.addEventListener("mouseDown", () => {
      moved = false;
    });
    transform.addEventListener("objectChange", () => {
      moved = true;
    });
    transform.addEventListener("mouseUp", (event) => {
      const object = transform.object;
      if (!moved || !object) return;
      callbacks.current.commit(
        object.userData.componentId,
        event.mode === "translate"
          ? {
              position: Number(object.position.y.toFixed(8)),
              offset_m: [
                Number(object.position.x.toFixed(8)),
                // Normalize -0 so an axial part stays axial.
                Number((-object.position.z).toFixed(8)) || 0,
              ],
            }
          : { rotation_deg: cadAngles(object.quaternion) },
      );
    });
    scene.add(new THREE.HemisphereLight(0xffffff, 0x777777, 2.5));
    const light = new THREE.DirectionalLight(0xffffff, 2);
    light.position.set(2, 3, 4);
    scene.add(light);
    const resize = new ResizeObserver(() => {
      const width = element.clientWidth,
        height = element.clientHeight;
      if (!width || !height) return;
      renderer.setSize(width, height);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      render();
    });
    resize.observe(element);
    let down = [0, 0];
    let handle = false;
    const pointerDown = (event: PointerEvent) => {
      handle = transform.dragging;
      down = [event.clientX, event.clientY];
    };
    const pointerUp = (event: PointerEvent) => {
      if (handle) return;
      if (Math.hypot(event.clientX - down[0], event.clientY - down[1]) > 4)
        return;
      const rect = element.getBoundingClientRect();
      const ray = new THREE.Raycaster();
      ray.setFromCamera(
        new THREE.Vector2(
          ((event.clientX - rect.left) / rect.width) * 2 - 1,
          (-(event.clientY - rect.top) / rect.height) * 2 + 1,
        ),
        camera,
      );
      const hit = ray
        .intersectObjects(group.children, true)
        .find((item) => typeof item.object.userData.componentId === "string");
      if (hit) callbacks.current.select(hit.object.userData.componentId);
    };
    const lost = (event: Event) => {
      event.preventDefault();
      callbacks.current.fallback(t("WebGL 컨텍스트를 잃어 2D로 전환했습니다."));
    };
    renderer.domElement.addEventListener("pointerdown", pointerDown);
    renderer.domElement.addEventListener("pointerup", pointerUp);
    renderer.domElement.addEventListener("webglcontextlost", lost);
    controls.update();
    engine.current = {
      scene,
      group,
      guides,
      canvas: renderer.domElement,
      camera,
      transform,
      controls,
      render,
    };
    return () => {
      resize.disconnect();
      transform.detach();
      transform.removeEventListener("change", render);
      transform.dispose();
      controls.dispose();
      disposeGroup(group);
      disposeGroup(guides);
      renderer.domElement.removeEventListener("pointerdown", pointerDown);
      renderer.domElement.removeEventListener("pointerup", pointerUp);
      renderer.domElement.removeEventListener("webglcontextlost", lost);
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
      engine.current = null;
      framed.current = "";
    };
  }, []);
  useEffect(() => {
    const current = engine.current;
    if (!current) return;
    current.transform.detach();
    disposeGroup(current.group);
    const selected = addRocketMeshes(
      current.group,
      design,
      report,
      interior,
      selection,
    );
    if (selected && tool !== "orbit") {
      const control = current.transform;
      control.setMode(tool);
      control.showX = control.showY = control.showZ = true;
      control.attach(selected);
    }
    if (interior && design.motor && "chamber_radius" in design.motor) {
      const motor = design.motor;
      const direction =
        motor.coordinate_system_orientation === "combustion_chamber_to_nozzle"
          ? -1
          : 1;
      const mesh = new THREE.Mesh(
        new THREE.CylinderGeometry(
          motor.chamber_radius,
          motor.chamber_radius,
          motor.chamber_height,
          24,
        ),
        new THREE.MeshStandardMaterial({ color: "#999999", roughness: 0.8 }),
      );
      mesh.position.y =
        (design.motor_position || 0) + direction * motor.chamber_position;
      mesh.userData.componentId = "motor";
      current.group.add(mesh);
    }
    const box = new THREE.Box3().setFromObject(current.group);
    const size = box.isEmpty() ? 1 : box.getSize(new THREE.Vector3()).length();
    const cg = new THREE.Mesh(
      new THREE.SphereGeometry(size * 0.01, 12, 8),
      new THREE.MeshBasicMaterial({ color: "#666666" }),
    );
    const [cgX, cgY] = report.effective.center_of_mass_lateral_m ?? [0, 0];
    cg.position.set(cgX, report.effective.center_of_mass_m, -cgY);
    current.group.add(cg);
    // Adding or removing a part shows everything; editing one keeps the view.
    const frame = [fit, ...design.components.map((part) => part.id)].join();
    if (framed.current !== frame && !box.isEmpty()) {
      framed.current = frame;
      frameBox(current.camera, current.controls, box, container.current);
    }
    current.render();
  }, [design, report, selection, interior, tool, fit]);
  useEffect(() => {
    const current = engine.current;
    if (!current) return;
    disposeGroup(current.guides);
    if (guide) {
      const extent = Math.max(
        0.2,
        ...report.components.flatMap((part) =>
          part.outline_z_radius_m.map(([z]) => Math.abs(z)),
        ),
      );
      const size = extent * 0.12;
      const arrow = (from: THREE.Vector3, to: THREE.Vector3, color: string) => {
        const direction = to.clone().sub(from);
        const length = direction.length();
        if (!length) return;
        const head = Math.min(size * 0.16, length / 3);
        current.guides.add(
          new THREE.ArrowHelper(
            direction.normalize(),
            from,
            length,
            color,
            head,
            head * 0.55,
          ),
        );
      };
      const origin = new THREE.Vector3(...guide.origin);
      arrow(
        origin,
        origin.clone().add(new THREE.Vector3(0, size, 0)),
        "#2464a6",
      );
      arrow(
        origin,
        origin.clone().add(new THREE.Vector3(size, 0, 0)),
        "#137354",
      );
      arrow(
        new THREE.Vector3(...guide.from),
        new THREE.Vector3(...guide.to),
        "#b65400",
      );
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(size * 0.045, 12, 8),
        new THREE.MeshBasicMaterial({ color: "#b65400" }),
      );
      dot.position.copy(origin);
      current.guides.add(dot);
      current.guides.traverse((object) => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Line) {
          const materials = Array.isArray(object.material)
            ? object.material
            : [object.material];
          materials.forEach((material) => {
            material.depthTest = false;
            material.depthWrite = false;
          });
        }
      });
    }
    current.render();
    if (guide) {
      current.canvas.dataset.guideField = guide.field;
      current.canvas.dataset.guideValue = String(guide.value);
    } else {
      delete current.canvas.dataset.guideField;
      delete current.canvas.dataset.guideValue;
    }
  }, [guide, report]);
  return (
    <div
      className="canvas-host"
      ref={container}
      role="img"
      aria-label={t("로켓 3D 형상")}
    />
  );
}
