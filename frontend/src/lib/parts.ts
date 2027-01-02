import { t } from "./i18n.ts";
import type { MaterialConfig, RocketDesign, SurfaceDesign } from "./types";

export type Part = RocketDesign["components"][number];
type Surface = SurfaceDesign["surface"];
type SurfaceKind = NonNullable<Surface["surface_type"]>;
/** Aerodynamic surfaces share one component type but differ for the user. */
export type PartKind =
  | Exclude<NonNullable<Part["component_type"]>, "surface">
  | SurfaceKind;
type Density = NonNullable<MaterialConfig["density_type"]>;

interface PartInputs {
  id: string;
  name: string;
  material: string;
  radius: number;
}

interface PartDefinition {
  label: string;
  /** Backend model that supplies the property form. */
  schema: string;
  drawing: "body" | "fin" | "internal" | "cad";
  /** Outer skin: on the body axis, with a surface finish. */
  airframe: boolean;
  /** Accepted material densities; empty when the part has a direct mass. */
  densities: Density[];
  /** Fields that a dedicated editor replaces in the generated form. */
  omit?: string[];
  positionReference: string;
  lengthReference?: string;
  /** Absent when the part only comes from an imported file. */
  create?: (inputs: PartInputs) => Part;
}

const surfacePart = { schema: "SurfaceDesign", airframe: true } as const;

function surfaceComponent(surface: (radius: number) => Surface) {
  return ({ id, name, material, radius }: PartInputs): Part => ({
    id,
    name,
    component_type: "surface",
    material,
    thickness: 0.001,
    surface: surface(radius),
  });
}

/**
 * Everything the editor needs to know about a kind of part. The type comes from
 * the backend schema, so a new component or surface type fails the type check
 * until it is described here.
 */
export const parts: Record<PartKind, PartDefinition> = {
  body_tube: {
    label: "동체",
    schema: "BodyTubeDesign",
    drawing: "body",
    airframe: true,
    densities: ["bulk"],
    positionReference: "기체 원점 → 동체 뒤끝",
    lengthReference: "동체 뒤끝 → 앞끝 · +z 방향",
    create: ({ radius, ...common }) => ({
      ...common,
      component_type: "body_tube",
      position: 0,
      length: 0.6,
      outer_radius: radius,
      thickness: 0.001,
    }),
  },
  nose: {
    ...surfacePart,
    label: "노즈",
    drawing: "body",
    densities: ["bulk"],
    positionReference: "기체 원점 → 노즈 끝",
    lengthReference: "노즈 끝 → 밑면 · −z 방향",
    create: surfaceComponent((radius) => ({
      surface_type: "nose",
      // The tip of a 0.2 m nose on the default 0.6 m tube.
      position: 0.8,
      rocket_radius: radius,
      length: 0.2,
      kind: "conical",
      base_radius: radius,
    })),
  },
  trapezoidal_fins: {
    ...surfacePart,
    label: "사다리꼴 핀",
    drawing: "fin",
    densities: ["bulk"],
    positionReference: "기체 원점 → 핀 루트 앞전",
    create: surfaceComponent((radius) => ({
      surface_type: "trapezoidal_fins",
      position: 0.12,
      rocket_radius: radius,
      n: 4,
      root_chord: 0.12,
      tip_chord: 0.05,
      span: 0.08,
      sweep_length: 0.035,
      cant_angle: 0,
    })),
  },
  elliptical_fins: {
    ...surfacePart,
    label: "타원형 핀",
    drawing: "fin",
    densities: ["bulk"],
    positionReference: "기체 원점 → 핀 루트 앞전",
    create: surfaceComponent((radius) => ({
      surface_type: "elliptical_fins",
      position: 0.12,
      rocket_radius: radius,
      n: 4,
      root_chord: 0.12,
      span: 0.08,
      cant_angle: 0,
    })),
  },
  tail: {
    ...surfacePart,
    label: "테일",
    drawing: "body",
    densities: ["bulk"],
    positionReference: "기체 원점 → 테일 앞끝",
    lengthReference: "테일 앞끝 → 뒤끝 · −z 방향",
    create: surfaceComponent((radius) => ({
      surface_type: "tail",
      position: 0.12,
      rocket_radius: radius,
      top_radius: radius,
      bottom_radius: radius * 0.8,
      length: 0.05,
    })),
  },
  mass: {
    label: "질량",
    schema: "MassComponentDesign",
    drawing: "internal",
    airframe: false,
    densities: [],
    positionReference: "기체 원점 → 부품 중심",
    create: ({ id, name }) => ({
      id,
      name,
      component_type: "mass",
      position: 0.4,
      mass: 0.1,
      radius: 0.015,
      length: 0.1,
    }),
  },
  line: {
    label: "줄 · 웨빙",
    schema: "LineDesign",
    drawing: "internal",
    airframe: false,
    densities: ["line"],
    positionReference: "기체 원점 → 부품 중심",
    create: ({ id, name, material }) => ({
      id,
      name,
      component_type: "line",
      material,
      position: 0.4,
      line_length: 1,
      packed_radius: 0.01,
      packed_length: 0.05,
    }),
  },
  parachute: {
    label: "낙하산",
    schema: "ParachuteDesign",
    drawing: "internal",
    airframe: false,
    densities: ["bulk", "surface"],
    omit: ["line_length", "line_mass"],
    positionReference: "기체 원점 → 부품 중심",
    create: ({ id, name, material }) => ({
      id,
      name,
      component_type: "parachute",
      material,
      position: 0.5,
      attachment_position: 0.55,
      canopy_area: 0.3,
      thickness: 0.0001,
      line_mass: 0.01,
      packed_radius: 0.02,
      packed_length: 0.08,
      deployment: { name, radius: 0.3, trigger: "apogee", lag: 0.1 },
    }),
  },
  cad: {
    label: "CAD 부품",
    schema: "CadPartDesign",
    drawing: "cad",
    airframe: false,
    densities: ["bulk"],
    positionReference: "기체 원점 → 부품 중심",
  },
};

export const partKinds = Object.keys(parts) as PartKind[];
export const creatableKinds = partKinds.filter((kind) => parts[kind].create);
export const surfaceKinds = partKinds.filter(
  (kind): kind is SurfaceKind => parts[kind].schema === surfacePart.schema,
);

/** The backend omits type tags that equal its defaults. */
export function partKind(part: Part): PartKind {
  if ("surface" in part) return part.surface.surface_type ?? "nose";
  return (part.component_type as Exclude<PartKind, SurfaceKind>) ?? "mass";
}

export const partDefinition = (part: Part) => parts[partKind(part)];

export function createPart(kind: PartKind, inputs: PartInputs): Part {
  const { create } = parts[kind];
  if (!create) throw new Error(t("이 부품은 파일로만 추가합니다: {0}", kind));
  return create(inputs);
}

/** Swap the surface type, keeping where and on what body it is mounted. */
export function changeSurface(part: SurfaceDesign, kind: SurfaceKind): Surface {
  const { position, rocket_radius: radius } = part.surface;
  const next = createPart(kind, { ...part, name: "", radius }) as SurfaceDesign;
  return { ...next.surface, position } as Surface;
}
