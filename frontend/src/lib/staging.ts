import { partDefinition } from "./parts.ts";
import type { Part } from "./parts.ts";
import { bracket } from "./replay.ts";
import type {
  EjectionChargeConfig,
  MultiStageTelemetry,
  RocketDesign,
  StageDesign,
  StageTetherConfig,
} from "./types";

export const TETHER_PRESETS = {
  elastic: {
    label: "탄성 쇼크코드",
    stiffness_n_m: 800,
    damping_ratio: 0.25,
    breaking_tension_n: 1500,
  },
  nylon: {
    label: "튜블러 나일론 웨빙",
    stiffness_n_m: 6000,
    damping_ratio: 0.18,
    breaking_tension_n: 8000,
  },
  kevlar: {
    label: "케블라 · HMPE 코드",
    stiffness_n_m: 25000,
    damping_ratio: 0.1,
    breaking_tension_n: 12000,
  },
} as const;

export type TetherPresetKey = keyof typeof TETHER_PRESETS;

function componentStationSpan(part: Part): [number, number] {
  if ("outer_radius" in part)
    return [part.position, part.position + part.length];
  if ("surface" in part) {
    const s = part.surface;
    const pos = typeof s.position === "number" ? s.position : s.position[2];
    if ("root_chord" in s) return [pos - s.root_chord, pos];
    return [pos - s.length, pos];
  }
  const len =
    "mass" in part
      ? (part.length ?? 0)
      : "packed_length" in part
        ? (part.packed_length ?? 0)
        : 0;
  return [part.position - len / 2, part.position + len / 2];
}

function componentCenter(part: Part): number {
  const [low, high] = componentStationSpan(part);
  return (low + high) / 2;
}

function ensureBulkMaterial(
  design: RocketDesign,
  materialId: string,
  materialName: string,
): { materials: RocketDesign["materials"]; id: string } {
  const materials = design.materials ?? {};
  const existing = Object.entries(materials).find(
    ([, m]) => (m.density_type ?? "bulk") === "bulk",
  );
  if (existing) return { materials, id: existing[0] };
  return {
    materials: {
      ...materials,
      [materialId]: {
        name: materialName,
        density: 1200,
        density_type: "bulk",
      },
    },
    id: materialId,
  };
}

/** Cut the tube that carries the lowest parts, so the first stage is more than its fins. */
function splitCarrierTube(
  design: RocketDesign,
  id: string,
  name: string,
): RocketDesign {
  const airframes = design.components
    .filter((c) => partDefinition(c).airframe)
    .sort((a, b) => componentCenter(a) - componentCenter(b));
  const lower = airframes.slice(0, Math.max(1, airframes.length >> 1));
  if (airframes.length < 2 || lower.some((c) => "outer_radius" in c))
    return design;
  const fore = Math.max(...lower.map((c) => componentStationSpan(c)[1]));
  const tube = design.components.find(
    (c) =>
      c.component_type === "body_tube" &&
      c.position < fore &&
      c.position + c.length > fore,
  );
  if (
    !tube ||
    !("outer_radius" in tube) ||
    design.components.length >= 64 ||
    design.joints?.some(
      (j) => j.component_id === tube.id || j.target_id === tube.id,
    )
  )
    return design;
  const cut = Number(
    Math.max(tube.position + tube.length / 2, fore).toFixed(4),
  );
  const piece = (position: number, length: number) => ({
    ...tube,
    position,
    length,
    ...(tube.mass_override == null
      ? {}
      : { mass_override: (tube.mass_override * length) / tube.length }),
  });
  return {
    ...design,
    components: design.components.flatMap((c) =>
      c.id === tube.id
        ? [
            { ...piece(tube.position, cut - tube.position), id, name },
            piece(cut, tube.position + tube.length - cut),
          ]
        : [c],
    ),
  };
}

/** Convert a single-stage design into a valid 2-stage design without losing parts. */
export function enableMultiStage(
  source: RocketDesign,
  options: {
    stage1Id: string;
    stage2Id: string;
    stage1Name: string;
    stage2Name: string;
    boosterTubeId: string;
    boosterTubeName: string;
    materialId: string;
    materialName: string;
  },
): RocketDesign {
  if (source.stages && source.stages.length >= 2) return source;
  const design = splitCarrierTube(
    source,
    options.boosterTubeId,
    options.boosterTubeName,
  );
  const airframes = design.components
    .filter((c) => partDefinition(c).airframe)
    .sort((a, b) => componentCenter(a) - componentCenter(b));

  let components = [...design.components];
  let materials = design.materials;
  let splitZ = 0.3;

  if (airframes.length >= 2) {
    // Keep nosecone / forward airframe in stage 2 and aft booster parts in stage 1.
    const splitIndex = Math.max(1, Math.floor(airframes.length / 2));
    const lowerSet = new Set(airframes.slice(0, splitIndex).map((c) => c.id));
    const upperFirst = airframes[splitIndex];
    splitZ = componentStationSpan(upperFirst)[0];
    components = components.map((c) => {
      if (partDefinition(c).airframe) {
        return {
          ...c,
          stage_id: lowerSet.has(c.id) ? options.stage1Id : options.stage2Id,
        };
      }
      return {
        ...c,
        stage_id:
          componentCenter(c) < splitZ ? options.stage1Id : options.stage2Id,
      };
    });
  } else {
    // Only one airframe component exists: place it in stage 2 and add an aft booster tube for stage 1.
    const aftEnd = Math.min(
      0,
      ...components.map((c) => componentStationSpan(c)[0]),
    );
    const radius =
      airframes[0]?.component_type === "body_tube"
        ? airframes[0].outer_radius
        : airframes[0]?.component_type === "surface"
          ? airframes[0].surface.rocket_radius
          : 0.025;
    const bulk = ensureBulkMaterial(
      design,
      options.materialId,
      options.materialName,
    );
    materials = bulk.materials;
    const boosterTube: Part = {
      id: options.boosterTubeId,
      name: options.boosterTubeName,
      component_type: "body_tube",
      material: bulk.id,
      stage_id: options.stage1Id,
      position: Number((aftEnd - 0.35).toFixed(4)),
      length: 0.35,
      outer_radius: radius,
      thickness: Math.min(0.002, radius * 0.5),
    };
    components = [
      boosterTube,
      ...components.map((c) => ({ ...c, stage_id: options.stage2Id })),
    ];
  }

  const stages: StageDesign[] = [
    {
      id: options.stage1Id,
      name: options.stage1Name,
      separation: {
        trigger: design.motor ? "burnout" : "apogee",
        trigger_value: 0,
        delay_s: 0,
        impulse_n_s: 2.0,
      },
    },
    {
      id: options.stage2Id,
      name: options.stage2Name,
      ignition_delay_s: 0.5,
    },
  ];

  const cleaned = {
    ...design,
    materials,
    components,
    stages,
    ...(design.su2_drag ? { su2_drag: null } : {}),
    ...(design.flight.record
      ? { flight: { ...design.flight, record: null } }
      : {}),
  };
  return cleaned;
}

/** Return to a single-stage design, stripping stage assignments cleanly. */
export function disableMultiStage(design: RocketDesign): RocketDesign {
  return {
    ...design,
    stages: [],
    components: design.components.map((component) => {
      const copy = { ...component };
      Reflect.deleteProperty(copy, "stage_id");
      return copy;
    }),
  };
}

/** Add a new uppermost stage (up to 4 stages total), ensuring it owns an airframe part. */
export function addUpperStage(
  design: RocketDesign,
  options: {
    stageId: string;
    stageName: string;
    tubeId: string;
    tubeName: string;
    materialId: string;
    materialName: string;
  },
): RocketDesign {
  const stages = design.stages ?? [];
  if (stages.length < 2 || stages.length >= 4) return design;
  const prevTop = stages[stages.length - 1];
  const prevTopAirframes = design.components
    .filter((c) => c.stage_id === prevTop.id && partDefinition(c).airframe)
    .sort((a, b) => componentCenter(a) - componentCenter(b));

  let components = [...design.components];
  let materials = design.materials;
  if (prevTopAirframes.length >= 2) {
    const moved = prevTopAirframes[prevTopAirframes.length - 1];
    components = components.map((c) =>
      c.id === moved.id ? { ...c, stage_id: options.stageId } : c,
    );
  } else {
    const foreEnd = Math.max(
      0.5,
      ...components.map((c) => componentStationSpan(c)[1]),
    );
    const radius =
      prevTopAirframes[0]?.component_type === "body_tube"
        ? prevTopAirframes[0].outer_radius
        : prevTopAirframes[0]?.component_type === "surface"
          ? prevTopAirframes[0].surface.rocket_radius
          : 0.025;
    const bulk = ensureBulkMaterial(
      design,
      options.materialId,
      options.materialName,
    );
    materials = bulk.materials;
    components.push({
      id: options.tubeId,
      name: options.tubeName,
      component_type: "body_tube",
      material: bulk.id,
      stage_id: options.stageId,
      position: Number(foreEnd.toFixed(4)),
      length: 0.25,
      outer_radius: radius,
      thickness: Math.min(0.002, radius * 0.5),
    });
  }

  const prevHasMotor = !!prevTop.motor;
  const updatedPrev: StageDesign = {
    ...prevTop,
    separation: prevTop.separation ?? {
      trigger: prevHasMotor ? "burnout" : "apogee",
      trigger_value: 0,
      delay_s: 0,
      impulse_n_s: 1.5,
    },
  };
  return {
    ...design,
    materials,
    components,
    stages: [
      ...stages.slice(0, -1),
      updatedPrev,
      {
        id: options.stageId,
        name: options.stageName,
        ignition_delay_s: 0.5,
      },
    ],
  };
}

/** Remove one stage; if fewer than 2 stages remain, revert to single-stage mode. */
export function removeStageById(
  design: RocketDesign,
  stageId: string,
): RocketDesign {
  const stages = design.stages ?? [];
  const idx = stages.findIndex((s) => s.id === stageId);
  if (idx < 0) return design;
  if (stages.length <= 2) return disableMultiStage(design);

  const remaining = stages.filter((s) => s.id !== stageId);
  const fallbackTarget = remaining[Math.min(idx, remaining.length - 1)].id;
  const normalized = remaining.map((stage, i) => {
    const copy: StageDesign = { ...stage };
    if (i === 0) {
      Reflect.deleteProperty(copy, "motor");
      Reflect.deleteProperty(copy, "tanks");
    }
    if (i === remaining.length - 1) {
      Reflect.deleteProperty(copy, "separation");
    } else if (!copy.separation) {
      const hasMotor = i === 0 ? !!design.motor : !!copy.motor;
      copy.separation = {
        trigger: hasMotor ? "burnout" : "apogee",
        trigger_value: 0,
        delay_s: 0,
        impulse_n_s: 1.5,
      };
    }
    return copy;
  });

  return {
    ...design,
    stages: normalized,
    components: design.components.map((c) =>
      c.stage_id === stageId ? { ...c, stage_id: fallbackTarget } : c,
    ),
  };
}

/** Compute valid default tether attachment stations and slack cord length. */
export function defaultStageTether(
  design: RocketDesign,
  lowerStageId: string,
  upperStageId: string,
): StageTetherConfig {
  const lowerParts = design.components.filter(
    (c) => c.stage_id === lowerStageId,
  );
  const upperParts = design.components.filter(
    (c) => c.stage_id === upperStageId,
  );
  const lowerFore = lowerParts.length
    ? Math.max(...lowerParts.map((c) => componentStationSpan(c)[1]))
    : 0.3;
  const upperAft = upperParts.length
    ? Math.min(...upperParts.map((c) => componentStationSpan(c)[0]))
    : lowerFore;
  const lowPos = Number(lowerFore.toFixed(4));
  const upPos = Number(upperAft.toFixed(4));
  const assembledGap = Math.abs(upPos - lowPos);
  return {
    length_m: Number(Math.max(3.0, assembledGap + 2.5).toFixed(2)),
    stiffness_n_m: TETHER_PRESETS.nylon.stiffness_n_m,
    damping_ratio: TETHER_PRESETS.nylon.damping_ratio,
    lower_attachment_m: lowPos,
    upper_attachment_m: upPos,
    breaking_tension_n: TETHER_PRESETS.nylon.breaking_tension_n,
    rupture_on_exceed: true,
  };
}

/** A small powder charge that fills the joint of these two stages. */
export function defaultEjectionCharge(
  design: RocketDesign,
  lowerStageId: string,
): EjectionChargeConfig {
  const inner = design.components.flatMap((c) =>
    c.component_type === "body_tube" && c.stage_id === lowerStageId
      ? [c.outer_radius - c.thickness]
      : [],
  );
  const diameter = Number((2 * Math.max(0.01, ...inner)).toFixed(4));
  return {
    charge_mass_g: 0.5,
    bay_diameter_m: diameter,
    bay_length_m: 0.1,
    stroke_m: diameter,
    shear_pins: 3,
    pin_strength_n: 100,
    friction_n: 20,
    vent_area_mm2: 0,
    burn_time_s: 0.005,
    gas_energy_j_kg: 219000,
  };
}

/** Largest gas force on the closed joint, without leaks, drag or thrust. */
export function chargeEstimate(charge: EjectionChargeConfig) {
  const area = (Math.PI * charge.bay_diameter_m ** 2) / 4;
  const pressure =
    ((charge.charge_mass_g ?? 0.5) *
      1e-3 *
      (charge.gas_energy_j_kg ?? 219000)) /
    (area * charge.bay_length_m);
  const held =
    (charge.shear_pins ?? 3) * (charge.pin_strength_n ?? 100) +
    (charge.friction_n ?? 20);
  return {
    pressure_pa: pressure,
    force_n: pressure * area,
    held_n: held,
    margin: held > 0 ? (pressure * area) / held : null,
  };
}

export interface SampledTetherPoint {
  name: string;
  lowerStageId: string;
  upperStageId: string;
  length_m: number;
  tension_n: number;
  distance_m: number;
  elongation_m: number;
  extension_rate_m_s: number;
  taut: boolean;
}

export interface SampledStagePoint {
  stageId: string;
  name: string;
  order: number;
  x_m: number;
  y_m: number;
  z_asl_m: number;
  speed_m_s: number;
  ended: boolean;
}

/** Interpolate decimated multi-stage and tether tracks at playback time `time`. */
/** Number of lower stages that have already left the uppermost stage. */
export function detachedStageCount(
  stages: { separation_time_s?: number | null }[] | null | undefined,
  time: number,
): number {
  return (stages ?? [])
    .slice(0, -1)
    .reduce(
      (count, stage, i) =>
        stage.separation_time_s != null && time >= stage.separation_time_s
          ? i + 1
          : count,
      0,
    );
}

export function sampleMultistageAt(
  multistage: MultiStageTelemetry | null | undefined,
  time: number,
): { stages: SampledStagePoint[]; tethers: SampledTetherPoint[] } {
  if (!multistage) return { stages: [], tethers: [] };
  const stages: SampledStagePoint[] = (multistage.stages ?? []).flatMap(
    (track) => {
      if (!track.data.length) return [];
      const times = track.data.map((r) => r[0]);
      const clamped = Math.max(
        times[0],
        Math.min(times[times.length - 1], time),
      );
      const { left, right, fraction: f } = bracket(times, clamped);
      const a = track.data[left];
      const b = track.data[right];
      const lerp = (col: number) => a[col] + (b[col] - a[col]) * f;
      const vx = lerp(4),
        vy = lerp(5),
        vz = lerp(6);
      return [
        {
          stageId: track.stage_id,
          name: track.name,
          order: track.order,
          x_m: lerp(1),
          y_m: lerp(2),
          z_asl_m: lerp(3),
          speed_m_s: Math.hypot(vx, vy, vz),
          ended: time > times[times.length - 1] + 1e-4,
        },
      ];
    },
  );
  const tethers: SampledTetherPoint[] = (multistage.tethers ?? []).flatMap(
    (track) => {
      if (!track.data.length) return [];
      const times = track.data.map((r) => r[0]);
      const clamped = Math.max(
        times[0],
        Math.min(times[times.length - 1], time),
      );
      const { left, right, fraction: f } = bracket(times, clamped);
      const a = track.data[left];
      const b = track.data[right];
      const lerp = (col: number) => a[col] + (b[col] - a[col]) * f;
      const tension = Math.max(0, lerp(1));
      const distance = lerp(2);
      const elongation = Math.max(0, lerp(3));
      return [
        {
          name: track.name,
          lowerStageId: track.lower_stage_id,
          upperStageId: track.upper_stage_id,
          length_m: track.length_m,
          tension_n: tension,
          distance_m: distance,
          elongation_m: elongation,
          extension_rate_m_s: lerp(4),
          taut: tension > 1e-3,
        },
      ];
    },
  );
  return { stages, tethers };
}
