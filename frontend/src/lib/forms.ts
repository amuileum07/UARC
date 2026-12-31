import { t } from "./i18n.ts";

/** The subset of Pydantic JSON Schema used by the existing configuration DTOs. */
export interface InputSchema {
  $ref?: string;
  $defs?: Record<string, InputSchema>;
  type?: string;
  title?: string;
  description?: string;
  properties?: Record<string, InputSchema>;
  additionalProperties?: InputSchema | boolean;
  anyOf?: InputSchema[];
  oneOf?: InputSchema[];
  prefixItems?: InputSchema[];
  items?: InputSchema;
  minItems?: number;
  maxItems?: number;
  minimum?: number;
  exclusiveMinimum?: number;
  default?: unknown;
  const?: string | number | boolean;
  enum?: string[];
}
export function resolveSchema(
  schema: InputSchema,
  root: InputSchema,
): InputSchema {
  if (!schema.$ref) return schema;
  const name = schema.$ref.split("/").at(-1) || "";
  const resolved = root.$defs?.[name];
  if (!resolved) throw new Error(t("설정 정의를 찾을 수 없습니다: {0}", name));
  return resolved;
}
export function variants(
  schema: InputSchema,
  root: InputSchema,
): InputSchema[] {
  const resolved = resolveSchema(schema, root);
  return (resolved.anyOf || resolved.oneOf || [resolved]).flatMap((branch) =>
    branch.anyOf || branch.oneOf
      ? variants(branch, root)
      : [resolveSchema(branch, root)],
  );
}
export function matchesSchema(value: unknown, schema: InputSchema): boolean {
  if (schema.const !== undefined) return value === schema.const;
  if (schema.type === "null") return value == null;
  if (schema.type === "array")
    return (
      Array.isArray(value) &&
      (!schema.minItems || value.length >= schema.minItems) &&
      (!schema.maxItems || value.length <= schema.maxItems)
    );
  if (schema.type === "object")
    return value !== null && typeof value === "object" && !Array.isArray(value);
  if (schema.type === "integer")
    return typeof value === "number" && Number.isInteger(value);
  return typeof value === schema.type;
}
export function seedValue(
  schema: InputSchema,
  root: InputSchema,
  key = "",
): unknown {
  const resolved = resolveSchema(schema, root);
  if (resolved.default !== undefined) return structuredClone(resolved.default);
  if (resolved.const !== undefined) return resolved.const;
  const branches = resolved.anyOf || resolved.oneOf;
  if (branches) return seedValue(branches[0], root, key);
  if (resolved.enum) return resolved.enum[0];
  if (resolved.type === "null") return null;
  if (resolved.type === "boolean") return false;
  if (resolved.type === "string") return "";
  if (resolved.type === "number" || resolved.type === "integer")
    return Math.max(
      resolved.minimum ?? 0,
      resolved.exclusiveMinimum === undefined
        ? 0
        : resolved.exclusiveMinimum + 1,
    );
  if (resolved.type === "array") {
    if (key === "initial_solution")
      return [0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0];
    if (key === "rtol" || key === "atol") return Array(13).fill(1e-6);
    const result =
      resolved.prefixItems?.map((item) => seedValue(item, root)) ||
      Array.from({ length: resolved.minItems || 2 }, () =>
        seedValue(resolved.items || {}, root),
      );
    if (result.every((item) => Array.isArray(item) && item.length === 2))
      return result.map((row, index) => [
        index,
        Array.isArray(row) ? row[1] : 0,
      ]);
    return result;
  }
  return Object.fromEntries(
    Object.entries(resolved.properties || {}).map(([name, item]) => [
      name,
      seedValue(item, root, name),
    ]),
  );
}
export function parseNumericTable(text: string): [number, number][] {
  const rows = text
    .trim()
    .split(/\r?\n/)
    .filter((line) => line.trim());
  if (rows.length < 2 || rows.length > 4096)
    throw new Error(t("표는 2~4096행이어야 합니다."));
  const points: [number, number][] = rows.map((line, i) => {
    const cells = line.trim().split(/[\s,;]+/);
    if (
      cells.length !== 2 ||
      cells.some((cell) => !Number.isFinite(Number(cell)))
    )
      throw new Error(t("{0}행: 두 개의 유효한 숫자가 필요합니다.", i + 1));
    return [Number(cells[0]), Number(cells[1])];
  });
  if (points.some((row, i) => i > 0 && row[0] <= points[i - 1][0]))
    throw new Error(t("첫 번째 열은 중복 없이 증가해야 합니다."));
  return points;
}
export const finSectionLabels = {
  square: "평판 사각 단면",
  rounded: "평판 · 둥근 앞뒤 가장자리",
  double_wedge: "대칭 이중 쐐기 (다이아몬드)",
  hexagonal: "대칭 육각 베벨 (앞·뒤 모따기)",
  airfoil: "대칭 에어포일·곡면",
  beveled: "복합 베벨",
} as const;
export const fieldLabels: Record<string, string> = {
  surface: "공력면",
  name: "이름",
  position: "위치",
  offset_m: "축 외 위치",
  length: "길이",
  outer_radius: "바깥 반경",
  thickness: "두께",
  mass: "질량",
  radius: "반경",
  root_chord: "루트 코드",
  tip_chord: "팁 코드",
  span: "스팬",
  sweep_length: "후퇴 길이",
  sweep_angle: "후퇴각",
  cant_angle: "캔트각",
  n: "핀 개수",
  haack_c: "Haack C",
  rocket_radius: "기체 반경",
  base_radius: "밑면 반경",
  top_radius: "앞쪽 반경",
  bottom_radius: "뒤쪽 반경",
  power: "형상 지수",
  bluffness: "끝단 둔화 비율",
  kind: "노즈 형상",
  density: "밀도",
  material: "재질",
  mass_override: "실측 질량",
  inertia: "관성 텐서",
  center_of_mass: "질량중심",
  overrides: "실측 기체 값",
  packed_radius: "수납 반경",
  packed_length: "수납 길이",
  canopy_area: "원단 면적",
  attachment_position: "부착 위치",
  line_mass: "줄 질량",
  line_length: "줄 전체 길이",
  lag: "전개 지연",
  drag_coefficient: "항력 계수",
  deployment: "낙하산 전개",
  trigger: "전개 조건",
  cd_s: "실측 Cd·A",
  sampling_rate: "전개 판정 주파수",
  noise: "기압 센서 잡음",
  height: "높이",
  porosity: "기공률",
  inclination: "발사 경사각",
  heading: "방위각",
  rail_length: "레일 길이",
  max_time: "최대 계산 시간",
  max_time_step: "최대 시간 간격",
  min_time_step: "최소 시간 간격",
  initial_solution: "초기 비행 상태",
  terminate_on_apogee: "최고점에서 계산 종료",
  rtol: "상대 오차 허용값",
  atol: "절대 오차 허용값",
  time_overshoot: "이벤트 사이 계산 허용",
  verbose: "상세 계산 로그",
  equations_of_motion: "운동 방정식",
  ode_solver: "ODE 계산기",
  simulation_mode: "자유도",
  samples: "반복 횟수 (2~500)",
  seed: "난수 시드",
  wind_east_std_m_s: "동쪽 풍속 표준편차",
  wind_transition_m: "바람 전환 높이",
  upper_wind_std_m_s: "상층 풍속 표준편차",
  independent_parachutes: "낙하산별 독립 표본",
  blend_height_m: "관측 보정 높이",
  change_east_m_s: "하강 중 동쪽 풍속 변화량",
  change_north_m_s: "하강 중 북쪽 풍속 변화량",
  change_duration_s: "풍속 변화 시간",
  east_m_s: "관측 풍속 동쪽 성분",
  north_m_s: "관측 풍속 북쪽 성분",
  wind_north_std_m_s: "북쪽 풍속 표준편차",
  mass_std_pct: "기체 질량 표준편차",
  drag_std_pct: "항력 계수 표준편차",
  thrust_std_pct: "추력 표준편차",
  rail_angle_std_deg: "발사각 표준편차",
  parachute_drag_std_pct: "낙하산 항력 면적 표준편차",
  parachute_delay_std_s: "낙하산 전개 지연 표준편차",
  separation_std_pct: "분리 힘 표준편차",
  charge_mass_g: "화약 질량",
  bay_diameter_m: "사출실 안지름",
  bay_length_m: "사출실 빈 공간 길이",
  stroke_m: "빠져나와야 할 결합부 길이",
  shear_pins: "전단핀 개수",
  pin_strength_n: "핀 1개 전단 강도",
  friction_n: "결합부 마찰력",
  vent_area_mm2: "가스가 새는 면적",
  burn_time_s: "화약 연소 시간",
  gas_energy_j_kg: "화약 가스 에너지 (R·T)",
  battery_voltage_v: "배터리 전압",
  battery_voltage_std_v: "배터리 전압 표준편차",
  battery_resistance_ohm: "배터리 내부 저항",
  wire_length_m: "점화기까지 전선 길이 (한 방향)",
  wire_awg: "전선 굵기 (AWG)",
  connection_resistance_ohm: "납땜·커넥터·스위치 저항 합계",
  connection_std_pct: "납땜·커넥터·스위치 저항 표준편차",
  igniter_resistance_ohm: "점화기 저항",
  igniter_std_pct: "점화기 저항 표준편차",
  required_current_a: "필요한 점화 전류",
  thrust_source: "추력",
  nozzle_radius: "노즐 반경",
  nozzle_position: "노즐 위치",
  dry_mass: "건조 질량",
  dry_inertia: "건조 관성 텐서",
  burn_time: "연소 시간",
  reshape_thrust_curve: "연소 시간·총 임펄스 재조정",
  interpolation_method: "곡선 보간",
  coordinate_system_orientation: "모터 좌표 방향",
  reference_pressure: "기준 기압",
  center_of_dry_mass_position: "건조 질량중심 위치",
  grain_number: "그레인 개수",
  grain_density: "그레인 밀도",
  grain_outer_radius: "그레인 바깥 반경",
  grain_initial_inner_radius: "그레인 초기 안쪽 반경",
  grain_initial_height: "그레인 초기 높이",
  grain_separation: "그레인 간격",
  grains_center_of_mass_position: "그레인 질량중심 위치",
  throat_radius: "목 반경",
  only_radial_burn: "반경 방향으로만 연소",
  chamber_radius: "연소실 반경",
  chamber_height: "연소실 높이",
  chamber_position: "연소실 위치",
  propellant_initial_mass: "초기 추진제 질량",
  motor_position: "모터 장착 위치",
  power_off_drag: "비추진 항력 계수",
  power_on_drag: "추진 중 항력 계수",
  rail_buttons: "레일 버튼",
  upper_button_position: "위쪽 버튼 위치",
  lower_button_position: "아래쪽 버튼 위치",
  angular_position: "버튼 각도",
  spherical_caps: "탱크 양 끝 구면 캡",
  flux_time: "유량 시간 범위",
  liquid: "액체",
  gas: "가스",
  liquid_mass: "액체 질량",
  gas_mass: "가스 질량",
  discretize: "탱크 계산 분할 수",
  gravity: "중력 가속도 직접 지정",
  max_expected_height: "대기 계산 상한 고도",
  pressure: "기압",
  temperature: "기온",
  wind_u: "동쪽 바람 u",
  wind_v: "북쪽 바람 v",
  atmosphere_file: "자료 파일 · 제공자",
  atmosphere_dictionary: "자료 변수 매핑",
  pressure_conversion_factor: "기압 단위 · 환산 계수",
  ensemble_member: "앙상블 멤버 번호",
};
export function fieldUnit(key: string) {
  if (key === "change_duration_s") return "s";
  if (key === "charge_mass_g") return "g";
  if (key === "vent_area_mm2") return "mm²";
  if (key === "gas_energy_j_kg") return "J/kg";
  if (key === "pin_strength_n" || key === "friction_n") return "N";
  if (key === "stroke_m" || key === "bay_diameter_m") return "m";
  if (key.endsWith("_std_pct")) return "%";
  if (key.endsWith("_std_deg")) return "°";
  if (key.endsWith("_ohm")) return "Ω";
  if (/^battery_voltage.*_v$/.test(key)) return "V";
  if (key.endsWith("_current_a")) return "A";
  if (key.endsWith("_std_s") && !key.endsWith("_m_s")) return "s";
  if (key === "gravity") return "m/s²";
  if (key.includes("inertia")) return "kg·m²";
  if (key === "noise" || key === "pressure" || key === "reference_pressure")
    return "Pa";
  if (key === "temperature") return "K";
  if (key === "wind_transition_m" || key === "blend_height_m") return "m";
  if (key.startsWith("wind_") || key.endsWith("_m_s")) return "m/s";
  if (key === "thrust_source") return "N";
  if (key === "density" || key.endsWith("_density")) return "kg/m³";
  if (key === "sampling_rate") return "Hz";
  if (key === "cd_s" || key === "canopy_area") return "m²";
  if (key === "mass_override" || /mass$/.test(key)) return "kg";
  if (/angle|inclination|heading/.test(key)) return "°";
  if (/time|lag/.test(key)) return "s";
  if (
    key === "offset_m" ||
    /radius|position|length|thickness|chord|span|height|separation|center_of_mass/.test(
      key,
    )
  )
    return "m";
  return "";
}
