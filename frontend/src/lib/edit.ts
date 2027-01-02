import { t } from "./i18n.ts";
import { compatibleMaterial } from "./materials.ts";
import { createPart, partDefinition, partKind, parts } from "./parts.ts";
import type { Part, PartKind } from "./parts.ts";
import type { MaterialConfig, RocketDesign } from "./types";
import { preserveFileWeather } from "./weather.ts";
import { alignLaunchElevation } from "./terrain.ts";

export const newId = () => crypto.randomUUID().replaceAll("-", "");

/** A new nose closes the front of the body instead of floating ahead of it. */
function seatNose(part: Part, others: Part[]): Part {
  if (partKind(part) !== "nose" || !("surface" in part)) return part;
  const { surface } = part;
  if (surface.surface_type !== "nose") return part;
  const ends = others.flatMap((other) =>
    "outer_radius" in other ? [other.position + other.length] : [],
  );
  if (!ends.length || others.some((other) => partKind(other) === "nose"))
    return part;
  const position = Number((Math.max(...ends) + surface.length).toFixed(6));
  return { ...part, surface: { ...surface, position } };
}

/** Add a default part, reusing a compatible material or creating one. */
export function addComponent(
  design: RocketDesign,
  kind: PartKind,
  inputs: { id: string; name: string; material: string; radius: number },
  materialName: string,
): RocketDesign {
  const materials = design.materials || {};
  const [density_type] = parts[kind].densities;
  const existing = Object.entries(materials).find(([, entry]) =>
    compatibleMaterial(entry, kind),
  )?.[0];
  const material = existing ?? inputs.material;
  const added: MaterialConfig = {
    name: materialName,
    density: density_type === "line" ? 0.001 : 1000,
    density_type,
  };
  const defaultStageId = design.stages?.at(-1)?.id;
  const created = seatNose(
    createPart(kind, { ...inputs, material }),
    design.components,
  );
  return {
    ...design,
    materials:
      existing || !density_type
        ? design.materials
        : { ...materials, [material]: added },
    components: [
      ...design.components,
      defaultStageId ? { ...created, stage_id: defaultStageId } : created,
    ],
  };
}

export const hasAirframe = (design: RocketDesign) =>
  design.components.some((component) => partDefinition(component).airframe);

export type MissingPart = "airframe" | "motor";

/** What a rocket still needs to leave the pad. */
export function missingPart(design: RocketDesign): MissingPart | null {
  if (!hasAirframe(design)) return "airframe";
  // A flight that starts in the air, such as a drop test, needs no motor.
  const moves =
    design.motor ||
    design.stages?.some((stage) => stage.motor) ||
    design.flight.initial_solution;
  return moves ? null : "motor";
}

export function componentRemovalIssue(
  design: RocketDesign,
  id: string,
): string {
  const target = design.components.find((component) => component.id === id);
  if (!target) return t("부품 목록에서 삭제할 항목을 선택하세요.");
  if (
    design.stages &&
    design.stages.length >= 2 &&
    target.stage_id &&
    partDefinition(target).airframe &&
    !design.components.some(
      (c) =>
        c.id !== id &&
        c.stage_id === target.stage_id &&
        partDefinition(c).airframe,
    )
  )
    return t(
      "각 단에는 동체 또는 공력면이 하나 이상 필요합니다. 같은 단에 다른 외형 부품을 배치한 뒤 삭제하세요.",
    );
  return "";
}

export function removeDesignComponent(
  design: RocketDesign,
  id: string,
): RocketDesign {
  if (componentRemovalIssue(design, id)) return design;
  const joints = design.joints?.filter(
    (joint) => joint.component_id !== id && joint.target_id !== id,
  );
  return {
    ...design,
    components: design.components.filter((component) => component.id !== id),
    ...(joints ? { joints } : {}),
  };
}

export function editDesign(
  design: RocketDesign,
  path: string[],
  value: unknown,
): RocketDesign {
  const updated = { ...design };
  let parent: object = updated;
  let original: object = design;
  for (const key of path.slice(0, -1)) {
    if (!Object.hasOwn(original, key))
      throw new Error(`Invalid design field: ${path.join(".")}`);
    const next: unknown = Reflect.get(original, key);
    if (!next || typeof next !== "object")
      throw new Error(`Invalid design field: ${path.join(".")}`);
    // Retain unrelated terrain/results references so scalar edits do not reload maps.
    const copy = Array.isArray(next) ? [...next] : { ...next };
    Reflect.set(parent, key, copy);
    original = next;
    parent = copy;
  }
  const key = path.at(-1);
  if (!key) throw new Error("A field path is required.");
  if (
    ["__proto__", "prototype", "constructor"].includes(key) &&
    !Object.hasOwn(parent, key)
  )
    throw new Error("Invalid design field.");
  const previous = Reflect.get(parent, key);
  Reflect.set(parent, key, value);
  if (key === "sweep_length" && value != null)
    Reflect.set(parent, "sweep_angle", null);
  if (key === "sweep_angle" && value != null)
    Reflect.set(parent, "sweep_length", null);
  // A measured section belongs to the imported planform and section only.
  if (key === "fin_section" && previous !== value)
    Reflect.deleteProperty(parent, "fin_profile");
  if (path.length === 3 && key === "surface") {
    Reflect.deleteProperty(parent, "fin_section");
    Reflect.deleteProperty(parent, "fin_profile");
  }
  if (key === "kind") {
    Reflect.deleteProperty(parent, "haack_c");
    Reflect.deleteProperty(parent, "power");
    if (value === "haack") Reflect.set(parent, "haack_c", 0.1);
    if (value === "powerseries") Reflect.set(parent, "power", 0.5);
    if (value === "haack" || value === "powerseries")
      Reflect.set(parent, "bluffness", 0);
  }
  if (
    path[0] === "environment" &&
    ["latitude", "longitude", "datum"].includes(key) &&
    previous !== value
  ) {
    updated.environment.terrain = null;
    updated.environment.terrain_mode = "flat";
    updated.environment.geoid_undulation_m = null;
  }
  if (path[0] === "environment") {
    if (
      ["date", "timezone", "latitude", "longitude", "datum"].includes(key) &&
      previous !== value &&
      updated.environment.pad_wind
    ) {
      updated.environment.pad_wind = null;
    }
    if (updated.environment.elevation_mode === "terrain")
      updated.environment =
        alignLaunchElevation(updated.environment) || updated.environment;
    updated.environment = preserveFileWeather(
      design.environment,
      updated.environment,
    );
  }
  return updated;
}

export function placeLaunchSite(
  design: RocketDesign,
  latitude: number,
  longitude: number,
): RocketDesign {
  if (
    !Number.isFinite(latitude) ||
    !Number.isFinite(longitude) ||
    Math.abs(latitude) > 90 ||
    Math.abs(longitude) > 180
  )
    throw new Error(t("유효한 위도·경도를 선택하세요."));
  if (
    design.environment.datum === "WGS84" &&
    design.environment.latitude === latitude &&
    design.environment.longitude === longitude
  )
    return design;
  return {
    ...design,
    environment: preserveFileWeather(design.environment, {
      ...design.environment,
      latitude,
      longitude,
      datum: "WGS84",
      terrain: null,
      terrain_mode: "flat",
      geoid_undulation_m: null,
      ...(design.environment.pad_wind ? { pad_wind: null } : {}),
    }),
  };
}
