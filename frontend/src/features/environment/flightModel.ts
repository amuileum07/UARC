import * as THREE from "three";
import * as Cesium from "cesium";
import { addRocketMeshes, disposeGroup } from "../../lib/rocketMeshes";
import { createWebGL2Canvas } from "../../lib/webgl";
import type { DesignReport, RocketDesign } from "../../lib/types";
import type { Frame } from "../../lib/replay";

function canopy() {
  const group = new THREE.Group();
  // Normalized display dimensions. Suspension lines stay in the local vertical
  // frame, independent of the last simulated airframe rotation.
  const panels = 12;
  for (let i = 0; i < panels; i++) {
    const a = (i * 2 * Math.PI) / panels;
    const shell = new THREE.SphereGeometry(
      0.45,
      6,
      10,
      a,
      (2 * Math.PI) / panels,
      0,
      Math.PI / 2,
    );
    shell.scale(1, 0.68, 1);
    const panel = new THREE.Mesh(
      shell,
      new THREE.MeshStandardMaterial({
        color: i % 2 ? "#ffffff" : "#8a8a8a",
        side: THREE.DoubleSide,
      }),
    );
    panel.position.z = 1.1;
    panel.rotateX(Math.PI / 2);
    group.add(panel);
    const line = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(),
      new THREE.Vector3(-0.45 * Math.cos(a), 0.45 * Math.sin(a), 1.1),
    ]);
    group.add(
      new THREE.Line(
        line,
        new THREE.LineBasicMaterial({
          color: "#444444",
        }),
      ),
    );
  }
  return group;
}

// A magnified Three.js glyph, projected onto the exact Cesium position.
// No independent animation clock or changes to the physical trajectory.
export function createFlightModel(
  viewer: Cesium.Viewer,
  design: RocketDesign,
  report: DesignReport,
  launch: Cesium.Cartesian3,
  onLost: () => void,
) {
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  const body = new THREE.Group();
  const shell = new THREE.Group();
  addRocketMeshes(shell, design, report);
  const box = new THREE.Box3().setFromObject(shell);
  const size = box.getSize(new THREE.Vector3()).length();
  if (!size) {
    disposeGroup(shell);
    throw Error("Empty flight model");
  }
  // Parts of a separated stage leave the model; what remains is centered on the marker.
  const order = new Map(design.stages?.map((stage, i) => [stage.id, i]));
  const partStage = new Map(
    design.components.map((c) => [c.id, order.get(c.stage_id ?? "") ?? 0]),
  );
  const boxes = new Map(
    shell.children.map((mesh) => [mesh, new THREE.Box3().setFromObject(mesh)]),
  );
  let detached = -1;
  const detach = (count: number) => {
    if (count === detached) return;
    detached = count;
    const rest = new THREE.Box3();
    for (const mesh of shell.children) {
      mesh.visible =
        !count || (partStage.get(mesh.userData.componentId) ?? 0) >= count;
      const part = boxes.get(mesh);
      if (mesh.visible && part) rest.union(part);
    }
    if (!rest.isEmpty())
      shell.position.copy(rest.getCenter(new THREE.Vector3())).negate();
  };
  detach(0);
  body.scale.setScalar(1 / size);
  body.add(shell);
  root.add(body);
  const chutes = [canopy(), canopy()];
  root.add(...chutes);
  scene.add(root, new THREE.HemisphereLight(0xffffff, 0x777777, 1.95));
  const light = new THREE.DirectionalLight(0xffffff, 2.4);
  light.position.set(-2, 4, 3);
  scene.add(light);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 12);
  camera.position.z = 5;
  const { canvas, context } = createWebGL2Canvas();
  const renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true });
  renderer.setSize(512, 512, false);
  canvas.className = "flight-model";
  canvas.setAttribute("aria-hidden", "true");
  let lost = false;
  const hideModel = () => {
    lost = true;
    canvas.hidden = true;
    onLost();
  };
  canvas.addEventListener("webglcontextlost", hideModel);
  viewer.container.appendChild(canvas);
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(launch);
  const meshToBody = new THREE.Quaternion().setFromAxisAngle(
    new THREE.Vector3(1, 0, 0),
    Math.PI / 2,
  );
  const view = new Cesium.Matrix4();
  const basis = new THREE.Matrix4();
  let point: Cesium.Cartesian3 | undefined;
  let pixels = 0;
  const stopRendering = viewer.scene.postRender.addEventListener(() => {
    if (lost) return;
    const pos =
      point &&
      Cesium.SceneTransforms.worldToWindowCoordinates(viewer.scene, point);
    if (
      !pos ||
      !point ||
      !pixels ||
      pos.x < 0 ||
      pos.y < 0 ||
      pos.x > viewer.scene.canvas.clientWidth ||
      pos.y > viewer.scene.canvas.clientHeight
    ) {
      canvas.hidden = true;
      return;
    }
    canvas.hidden = false;
    canvas.style.transform = `translate(${pos.x - pixels / 2}px, ${pos.y - pixels / 2}px)`;
    Cesium.Matrix4.multiply(viewer.camera.viewMatrix, enu, view);
    basis.fromArray(Cesium.Matrix4.toArray(view));
    root.quaternion.setFromRotationMatrix(basis);
    renderer.render(scene, camera);
    canvas.dataset.rendered = "true";
  });
  return {
    show(
      frame: Frame,
      position: Cesium.Cartesian3,
      tracking: boolean,
      detachedStages: number,
    ) {
      point = position;
      detach(detachedStages);
      const q = frame.attitude;
      if (!q) {
        pixels = 0;
        return;
      }
      body.quaternion.set(q[1], q[2], q[3], q[0]).multiply(meshToBody);
      const n = Math.min(chutes.length, frame.canopies);
      chutes.forEach((c, i) => {
        c.visible = i < n;
        c.position.x = n > 1 ? (i === 0 ? -0.42 : 0.42) : 0;
        c.scale.setScalar(n > 1 ? 0.88 : 1);
      });
      canvas.dataset.canopies = String(n);
      const length = tracking
        ? Math.min(170, viewer.scene.canvas.clientHeight * (n ? 0.28 : 0.45))
        : 55;
      pixels = length * 3;
      root.scale.setScalar(2 / 3);
      canvas.style.width = canvas.style.height = `${pixels}px`;
    },
    destroy() {
      stopRendering();
      canvas.removeEventListener("webglcontextlost", hideModel);
      disposeGroup(root);
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
  };
}
