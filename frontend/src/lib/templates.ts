import { t } from "./i18n.ts";
import type { MassBasedTankConfig, RocketDesign } from "./types";
type Motor = NonNullable<RocketDesign["motor"]>;
export type MotorKind = NonNullable<Motor["motor_type"]>;
export const motorLabels = {
  generic: "일반 모터",
  solid: "고체 모터",
  liquid: "액체 모터",
  hybrid: "하이브리드 모터",
};
export function createMotor(
  kind: MotorKind,
  old: RocketDesign["motor"],
): Motor {
  const common = {
    thrust_source: old?.thrust_source ?? [
      [0, 0],
      [0.05, 60],
      [0.9, 60],
      [1, 0],
    ],
    nozzle_radius: old?.nozzle_radius ?? 0.01,
    dry_mass: old?.dry_mass ?? 0.15,
    dry_inertia:
      old?.dry_inertia ?? ([0.001, 0.001, 0.0001] as [number, number, number]),
    burn_time: old?.burn_time ?? 1,
    nozzle_position: old?.nozzle_position ?? 0,
    reshape_thrust_curve: old?.reshape_thrust_curve ?? false,
    interpolation_method: old?.interpolation_method ?? "linear",
    coordinate_system_orientation:
      old?.coordinate_system_orientation ?? "nozzle_to_combustion_chamber",
    reference_pressure: old?.reference_pressure ?? null,
    center_of_dry_mass_position: old?.center_of_dry_mass_position ?? 0.07,
  };
  if (kind === "generic")
    return {
      ...common,
      motor_type: kind,
      chamber_radius: 0.018,
      chamber_height: 0.12,
      chamber_position: 0.07,
      propellant_initial_mass: 0.1,
    };
  if (kind === "liquid") return { ...common, motor_type: kind };
  return {
    ...common,
    motor_type: kind,
    grain_number: 1,
    grain_density: 1800,
    grain_outer_radius: 0.018,
    grain_initial_inner_radius: 0.008,
    grain_initial_height: 0.05,
    grain_separation: 0,
    grains_center_of_mass_position: 0.07,
    throat_radius: 0.005,
    only_radial_burn: kind === "hybrid",
  };
}
export function createTank(): MassBasedTankConfig {
  return {
    name: t("사용자 탱크"),
    position: 0.15,
    radius: 0.02,
    height: 0.2,
    flux_time: 1,
    liquid: { name: t("사용자 액체"), density: 1000 },
    gas: { name: t("사용자 기체"), density: 1.2 },
    liquid_mass: [
      [0, 0.08],
      [1, 0.01],
    ],
    gas_mass: [
      [0, 0.0002],
      [1, 0.00028],
    ],
    spherical_caps: false,
    discretize: 100,
  };
}
