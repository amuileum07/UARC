import { t } from "./i18n.ts";
import { cadOutlines } from "./cadOutline.ts";
import type {
  CadPartDesign,
  ComponentMassProperties,
  DesignReport,
  JointConfig,
  ResolvedPose,
  RocketDesign,
} from "./types";

import { partDefinition } from "./parts.ts";

export type Anchor = "aft" | "center" | "fore";
export function station(part: ComponentMassProperties, anchor: Anchor): number {
  const zs = part.outline_z_radius_m.map(([z]) => z);
  if (!zs.length || anchor === "center") return part.center_of_mass_m;
  return anchor === "aft" ? Math.min(...zs) : Math.max(...zs);
}

/** The stored position is a mounting reference; CAD materials can move its CG away. */
export function alignedPosition(
  position: number,
  part: ComponentMassProperties,
  own: Anchor,
  target: ComponentMassProperties,
  anchor: Anchor,
): number {
  return position + (station(target, anchor) - station(part, own));
}

/** Fixed-axis rotations that turn one axis of a CAD file toward the nose. */
export const noseAxes: Record<string, [number, number, number]> = {
  "+Z": [0, 0, 0],
  "−Z": [180, 0, 0],
  "+X": [0, -90, 0],
  "−X": [0, 90, 0],
  "+Y": [90, 0, 0],
  "−Y": [-90, 0, 0],
};

/** The file axis that points to the nose, or "" for any other rotation. */
export const noseAxis = (angles: readonly number[]): string =>
  Object.keys(noseAxes).find((axis) =>
    noseAxes[axis].every((angle, i) => angle === angles[i]),
  ) ?? "";

/** Turn a CAD part toward the nose about its center and keep its rear in place. */
export function pointToNose(
  part: CadPartDesign,
  centroid: readonly number[],
  axis: string,
): CadPartDesign {
  const rear = (item: CadPartDesign) =>
    Math.min(...cadOutlines(item, centroid).flatMap((o) => o.map(([z]) => z)));
  const turned = { ...part, rotation_deg: noseAxes[axis] };
  const position = rounded(part.position + rear(part) - rear(turned));
  return { ...turned, position };
}

type Component = RocketDesign["components"][number];
// Nanometre steps hide round-off; "|| 0" also turns -0 into 0.
const rounded = (value: number) => Number(value.toFixed(9)) || 0;
const offsetOf = (part: Component): [number, number] =>
  ("offset_m" in part && part.offset_m) || [0, 0];

/** Tubes and aerodynamic surfaces stay on the body axis. */
export function axialOnly(part: Component): boolean {
  return partDefinition(part).airframe;
}

export function placed(part: Component, pose: ResolvedPose): Component {
  const position = rounded(pose.position_m);
  const [x, y] = pose.offset_m ?? [0, 0];
  if ("surface" in part)
    return {
      ...part,
      surface: { ...part.surface, position },
    } as Component;
  if (axialOnly(part)) return { ...part, position } as Component;
  return {
    ...part,
    position,
    offset_m: [rounded(x), rounded(y)],
    ...(part.component_type === "cad" && pose.rotation_deg
      ? { rotation_deg: pose.rotation_deg }
      : {}),
  } as Component;
}

/** Joints override stored positions; draw components where the backend put them. */
export function applyPoses(
  design: RocketDesign,
  report: DesignReport,
): RocketDesign {
  if (!report.joints?.length) return design;
  const poses = new Map(report.joints.map((pose) => [pose.component_id, pose]));
  return {
    ...design,
    components: design.components.map((part) => {
      const pose = poses.get(part.id);
      return pose ? placed(part, pose) : part;
    }),
  };
}

/** Components that do not already follow this one. */
export function jointTargets(design: RocketDesign, id: string): Component[] {
  const parents = new Map(
    (design.joints ?? []).map((j) => [j.component_id, j.target_id]),
  );
  return design.components.filter((part) => {
    let node: string | undefined = part.id;
    for (let depth = 0; node && depth <= parents.size; depth++) {
      if (node === id) return false;
      node = parents.get(node);
    }
    return true;
  });
}

/** A joint to this target that keeps the current pose, and any previous settings. */
export function createJoint(
  design: RocketDesign,
  report: DesignReport,
  id: string,
  targetId: string,
  previous?: JointConfig,
): JointConfig {
  const shown = applyPoses(design, report);
  const part = shown.components.find((c) => c.id === id);
  const target = shown.components.find((c) => c.id === targetId);
  const own = report.components.find((c) => c.id === id);
  const base = report.components.find((c) => c.id === targetId);
  if (!part || !target || !own || !base)
    throw new Error(t("구속할 부품을 찾을 수 없습니다."));
  const [x, y] = offsetOf(part);
  const [x0, y0] = offsetOf(target);
  const anchor = previous?.anchor ?? "aft";
  const targetAnchor = previous?.target_anchor ?? "fore";
  const angle = previous?.angle_deg ?? 0;
  const c = Math.cos((angle * Math.PI) / 180);
  const s = Math.sin((angle * Math.PI) / 180);
  const joint: JointConfig = {
    component_id: id,
    target_id: targetId,
    joint_type: "fixed",
    anchor,
    target_anchor: targetAnchor,
    gap_m: rounded(station(own, anchor) - station(base, targetAnchor)),
    // The joint turns this offset by its angle, so store it unturned.
    offset_m: axialOnly(part)
      ? [0, 0]
      : [
          rounded(c * (x - x0) + s * (y - y0)),
          rounded(c * (y - y0) - s * (x - x0)),
        ],
    angle_deg: angle,
  };
  return withJointType(joint, previous?.joint_type ?? "fixed");
}

export function withJointType(
  joint: JointConfig,
  type: NonNullable<JointConfig["joint_type"]>,
): JointConfig {
  const gap = joint.gap_m ?? 0;
  const angle = joint.angle_deg ?? 0;
  return {
    ...joint,
    joint_type: type,
    gap_limits_m:
      type === "slider" ? [rounded(gap - 0.01), rounded(gap + 0.01)] : null,
    angle_limits_deg:
      type === "revolute"
        ? [Math.min(-180, angle), Math.max(180, angle)]
        : null,
  };
}
