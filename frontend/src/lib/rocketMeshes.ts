import * as THREE from "three";
import { cadMesh } from "./cadMesh.ts";
import { PART_COLORS, previewParts } from "./geometry.ts";
import type { DesignReport, RocketDesign } from "./types";
export function disposeGroup(group: THREE.Group) {
  group.traverse((object) => {
    if (object instanceof THREE.Mesh || object instanceof THREE.Line) {
      object.geometry.dispose();
      const materials = Array.isArray(object.material)
        ? object.material
        : [object.material];
      materials.forEach((material) => {
        material.dispose();
      });
    }
  });
  group.clear();
}

export function addRocketMeshes(
  group: THREE.Group,
  design: RocketDesign,
  report: DesignReport,
  interior = false,
  selection = "",
) {
  let selected: THREE.Mesh | undefined;
  const parts = previewParts(design, report);
  for (const part of parts) {
    if (part.type === "internal" && !interior) continue;
    const material = new THREE.MeshStandardMaterial({
      color: part.id === selection ? "#666666" : PART_COLORS[part.type],
      roughness: 0.8,
      metalness: 0.05,
      transparent: interior && part.type === "body",
      opacity: interior && part.type === "body" ? 0.28 : 1,
      side: THREE.DoubleSide,
      depthWrite: !(interior && part.type === "body"),
    });
    const solid = design.components.find((c) => c.id === part.id);
    if (solid?.component_type === "cad") {
      const centroid = report.components.find(
        (p) => p.id === part.id,
      )?.cad_centroid_m;
      if (!centroid) {
        material.dispose();
        continue;
      }
      material.color.set(part.id === selection ? "#008b91" : "#678da4");
      const mesh = cadMesh(solid, centroid, material);
      group.add(mesh);
      if (part.id === selection) selected = mesh;
    } else if (part.type === "fin") {
      const outline = report.components.find(
        (p) => p.id === part.id,
      )?.fin_outline_m;
      if (!outline) {
        material.dispose();
        continue;
      }
      const shape = new THREE.Shape(
        outline.map(([r, z]) => new THREE.Vector2(r, z)),
      );
      for (let i = 0; i < part.count; i++) {
        const geometry = new THREE.ExtrudeGeometry(shape, {
          depth: part.thickness,
          bevelEnabled: false,
        });
        geometry.translate(0, 0, -part.thickness / 2);
        geometry.rotateX((part.cant * Math.PI) / 180);
        geometry.translate(part.radius, part.station, 0);
        geometry.rotateY((i * 2 * Math.PI) / part.count);
        const mesh = new THREE.Mesh(geometry, material.clone());
        mesh.userData.componentId = part.id;
        group.add(mesh);
      }
      material.dispose();
    } else if (part.profile.length > 1) {
      const geometry = new THREE.LatheGeometry(
        part.profile.map(([z, r]) => new THREE.Vector2(Math.max(0, r), z)),
        48,
      );
      const mesh = new THREE.Mesh(geometry, material);
      mesh.position.set(part.offset[0], 0, -part.offset[1]);
      mesh.userData.componentId = part.id;
      group.add(mesh);
    } else {
      material.dispose();
    }
  }

  return selected;
}
