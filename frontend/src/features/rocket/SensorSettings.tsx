import { useEffect, useState } from "react";
import { NumberField } from "../../components/Fields";
import { sensorOptions, toggleSensor } from "../../lib/analysis";
import { desktopApi } from "../../lib/bridge";
import {
  applySensorPreset,
  asAxes,
  pressureNoiseMode,
  sensorModified,
} from "../../lib/sensorPresets";
import type { SensorConfig, SensorPreset } from "../../lib/types";
import { useWorkspace } from "../../workspace";

type Option = (typeof sensorOptions)[number];
type AxisValues = NonNullable<SensorConfig["noise_density"]>;

function AxisFields({
  label,
  unit,
  value,
  onChange,
  scalar,
}: {
  label: string;
  unit: string;
  value: AxisValues;
  onChange: (value: AxisValues) => void;
  scalar: boolean;
}) {
  return (
    <>
      {!scalar && (
        <label className="check">
          <input
            type="checkbox"
            checked={Array.isArray(value)}
            onChange={(event) =>
              onChange(event.target.checked ? asAxes(value) : asAxes(value)[0])
            }
          />
          {label} 축별 입력
        </label>
      )}
      {Array.isArray(value) ? (
        <>
          <small>공통값으로 바꾸면 X축 값을 사용합니다.</small>
          {["X", "Y", "Z"].map((axis, i) => (
            <NumberField
              key={axis}
              label={`${label} · ${axis}`}
              value={value[i]}
              unit={unit}
              onChange={(number) => {
                const next = asAxes(value);
                next[i] = number;
                onChange(next);
              }}
            />
          ))}
        </>
      ) : (
        <NumberField
          label={label}
          unit={unit}
          value={value}
          onChange={onChange}
        />
      )}
    </>
  );
}

function DeviceSettings({
  option: { kind, label, unit },
  device,
  presets,
}: {
  option: Option;
  device: SensorConfig;
  presets: SensorPreset[];
}) {
  const { act, edit } = useWorkspace();
  const update = (values: Partial<SensorConfig>) =>
    edit(["flight", "sensors", kind], { ...device, ...values });
  const selected = presets.find(
    (p) => p.settings.preset_id === device.preset_id,
  );
  const scalar = kind === "barometer";
  const modified = selected && sensorModified(device, selected);
  return (
    <div className="sensor-fields" data-sensor={kind}>
      <label className="field">
        {label} 프리셋
        <select
          value={device.preset_id ?? ""}
          onChange={(event) =>
            update(
              applySensorPreset(
                device,
                presets.find(
                  (p) => p.settings.preset_id === event.target.value,
                ),
              ),
            )
          }
        >
          <option value="">직접 입력 · 현재 값 유지</option>
          {device.preset_id && !selected && (
            <option value={device.preset_id}>
              {device.preset_id} · 저장된 값
            </option>
          )}
          {presets.map(({ manufacturer, model, settings }) => (
            <option key={settings.preset_id} value={settings.preset_id ?? ""}>
              {manufacturer} · {model}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <div className="sensor-source">
          <strong>
            {selected.model} · {modified ? "사용자 수정" : "프리셋 적용"}
          </strong>
          <p>{selected.conditions}</p>
          <small>{selected.reference}</small>
          <div className="button-row">
            <button
              type="button"
              title={selected.url}
              onClick={() =>
                void act(async () => {
                  const id = selected.settings.preset_id;
                  if (id)
                    await (await desktopApi()).open_sensor_reference(kind, id);
                })
              }
            >
              공식 데이터시트
            </button>
            <button
              type="button"
              disabled={!modified}
              onClick={() => update(applySensorPreset(device, selected))}
            >
              프리셋 복원
            </button>
          </div>
        </div>
      )}
      <NumberField
        label={`${label} 측정 주파수`}
        integer
        unit="Hz"
        value={device.sampling_rate_hz}
        onChange={(sampling_rate_hz) => update({ sampling_rate_hz })}
      />
      <NumberField
        label={`${label} 장착 위치`}
        unit="m"
        value={device.position_m ?? 0}
        onChange={(position_m) => update({ position_m })}
      />
      {scalar && (
        <label className="field">
          기압계 잡음 입력 방식
          <select
            value={device.noise_rms != null ? "rms" : "density"}
            onChange={(event) =>
              update(pressureNoiseMode(device, event.target.value === "rms"))
            }
          >
            <option value="rms">측정당 RMS 잡음</option>
            <option value="density">잡음 밀도</option>
          </select>
        </label>
      )}
      {scalar && device.noise_rms != null ? (
        <NumberField
          label="기압계 RMS 잡음"
          unit="Pa"
          value={device.noise_rms}
          onChange={(noise_rms) => update({ noise_rms })}
        />
      ) : (
        <>
          <AxisFields
            scalar={scalar}
            label={`${label} 잡음 밀도`}
            unit={`${unit}/√Hz`}
            value={device.noise_density ?? 0}
            onChange={(noise_density) => update({ noise_density })}
          />
          <label className="check">
            <input
              type="checkbox"
              checked={device.noise_bandwidth_hz != null}
              onChange={(event) =>
                update({
                  noise_bandwidth_hz: event.target.checked
                    ? Math.max(1, device.sampling_rate_hz) / 2
                    : null,
                })
              }
            />
            {label} 잡음 대역폭 지정
          </label>
          {device.noise_bandwidth_hz != null && (
            <NumberField
              label={`${label} 잡음 대역폭`}
              unit="Hz"
              value={device.noise_bandwidth_hz}
              onChange={(noise_bandwidth_hz) => update({ noise_bandwidth_hz })}
            />
          )}
          <small>
            측정당 RMS 잡음 = 잡음 밀도 × √(
            {device.noise_bandwidth_hz == null ? "측정 주파수" : "잡음 대역폭"})
          </small>
        </>
      )}
      <AxisFields
        scalar={scalar}
        label={`${label} 바이어스`}
        unit={unit}
        value={device.constant_bias ?? 0}
        onChange={(constant_bias) => update({ constant_bias })}
      />
    </div>
  );
}

export function SensorSettings() {
  const { design, edit } = useWorkspace();
  const sensors = design.flight.sensors;
  const [presets, setPresets] = useState<SensorPreset[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    void desktopApi()
      .then((api) => api.get_sensor_presets())
      .then((value) => {
        if (active) setPresets(value);
      })
      .catch((reason: unknown) => {
        if (active) setError(String(reason));
      });
    return () => {
      active = false;
    };
  }, []);
  return (
    <>
      {sensors && (
        <p className="muted">
          프리셋을 선택하거나 복원하면 측정 주파수와 잡음 설정이 바뀌고
          바이어스는 0으로 돌아갑니다. 장착 위치는 유지됩니다. 모든 값을 수정할
          수 있습니다.
        </p>
      )}
      {sensors && error && (
        <p role="alert">프리셋을 불러오지 못했습니다. {error}</p>
      )}
      {sensorOptions.map((option) => {
        const { kind, label } = option;
        const device = sensors?.[kind];
        return (
          <div key={kind}>
            <label className="check">
              <input
                type="checkbox"
                checked={!!device}
                onChange={(event) =>
                  edit(
                    ["flight", "sensors"],
                    toggleSensor(sensors, kind, event.target.checked),
                  )
                }
              />
              {label}
            </label>
            {device && (
              <DeviceSettings
                option={option}
                device={device}
                presets={presets.filter((preset) => preset.kind === kind)}
              />
            )}
          </div>
        );
      })}
    </>
  );
}
