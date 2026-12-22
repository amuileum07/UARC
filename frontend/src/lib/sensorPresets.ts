import type { SensorConfig, SensorPreset } from "./types";

type AxisValues = NonNullable<SensorConfig["noise_density"]>;

export function applySensorPreset(
  current: SensorConfig,
  preset?: SensorPreset,
): SensorConfig {
  // Detaching a preset keeps the numbers, including any calibration edits.
  if (!preset) return { ...current, preset_id: null };
  return {
    ...structuredClone(preset.settings),
    position_m: current.position_m ?? 0,
  };
}

export function sensorModified(device: SensorConfig, preset: SensorPreset) {
  const base = preset.settings;
  return (
    device.sampling_rate_hz !== base.sampling_rate_hz ||
    (device.noise_bandwidth_hz ?? null) !== (base.noise_bandwidth_hz ?? null) ||
    (device.noise_rms ?? null) !== (base.noise_rms ?? null) ||
    !sameAxes(device.noise_density ?? 0, base.noise_density ?? 0) ||
    !sameAxes(device.constant_bias ?? 0, base.constant_bias ?? 0)
  );
}

function sameAxes(a: AxisValues, b: AxisValues) {
  const other = asAxes(b);
  return asAxes(a).every((value, i) => value === other[i]);
}

export function asAxes(value: AxisValues): [number, number, number] {
  return Array.isArray(value) ? [...value] : [value, value, value];
}

export function pressureNoiseMode(
  device: SensorConfig,
  rms: boolean,
): SensorConfig {
  // Change the input units without changing the expected per-sample deviation.
  if ((device.noise_rms != null) === rms) return device;
  const rate = Math.max(1, device.sampling_rate_hz);
  if (rms) {
    const bandwidth = device.noise_bandwidth_hz ?? rate;
    return {
      ...device,
      noise_rms:
        asAxes(device.noise_density ?? 0)[0] *
        Math.sqrt(Math.max(0, bandwidth)),
      noise_density: 0,
      noise_bandwidth_hz: null,
    };
  }
  return {
    ...device,
    noise_rms: null,
    noise_density: (device.noise_rms ?? 0) / Math.sqrt(rate),
    noise_bandwidth_hz: null,
  };
}
