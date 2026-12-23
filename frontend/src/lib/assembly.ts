import type { ComponentMassProperties } from "./types";

export type Anchor = "aft" | "center" | "fore";
export function station(part: ComponentMassProperties, anchor: Anchor): number {
  const zs = part.outline_z_radius_m.map(([z]) => z);
  if (!zs.length || anchor === "center") return part.center_of_mass_m;
  return anchor === "aft" ? Math.min(...zs) : Math.max(...zs);
}

export function alignedPosition(
  part: ComponentMassProperties,
  own: Anchor,
  target: ComponentMassProperties,
  anchor: Anchor,
): number {
  return part.center_of_mass_m + (station(target, anchor) - station(part, own));
}
