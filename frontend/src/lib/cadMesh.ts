import * as THREE from "three";
import type { CadPartDesign } from "./types";

type Triple = [number, number, number];
// Rocket axes (x,y,z) map to Three.js (x,z,-y), preserving handedness.
const BODY_TO_SCENE_BASIS = new THREE.Quaternion().setFromAxisAngle(
  new THREE.Vector3(1, 0, 0),
  -Math.PI / 2,
);

export function cadOrientation(angles: Triple) {
  const [x, y, z] = angles.map(THREE.MathUtils.degToRad);
  return BODY_TO_SCENE_BASIS.clone().multiply(
    new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z, "ZYX")),
  );
}

export function cadAngles(orientation: THREE.Quaternion): Triple {
  const body = BODY_TO_SCENE_BASIS.clone()
    .invert()
    .multiply(orientation)
    .normalize();
  const e = new THREE.Euler().setFromQuaternion(body, "ZYX");
  const degrees = (v: number) => Number(THREE.MathUtils.radToDeg(v).toFixed(8));
  return [degrees(e.x), degrees(e.y), degrees(e.z)];
}

export function cadMesh(
  part: CadPartDesign,
  centroid: Triple,
  material: THREE.Material,
) {
  const geometry = new THREE.BufferGeometry();
  const bodies = [part.solid, ...(part.other_solids ?? [])];
  const values = new Float32Array(
    bodies.reduce((n, s) => n + s.faces.length, 0) * 9,
  );
  let i = 0;
  for (const body of bodies)
    for (const triangle of body.faces)
      for (const index of triangle) {
        const vertex = body.vertices_m[index];
        for (let axis = 0; axis < 3; axis++)
          values[i++] = vertex[axis] - centroid[axis];
      }
  geometry.setAttribute("position", new THREE.BufferAttribute(values, 3));
  geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, material);
  const [x, y] = part.offset_m ?? [0, 0];
  mesh.position.set(x, part.position, -y);
  mesh.quaternion.copy(cadOrientation(part.rotation_deg ?? [0, 0, 0]));
  mesh.userData.componentId = part.id;
  return mesh;
}
