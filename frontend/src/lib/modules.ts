import type { Circuit, CircuitPart } from "./types";

export type RadioProfile = Circuit["radios"][number];

/** Settings of the serial radios as they ship. */
const E220: RadioProfile = {
  kind: "lora-e220",
  baud: 9600,
  air_rate_bps: 2400,
  period_ms: 500,
  link_ms: 50,
};
const E22: RadioProfile = { ...E220, kind: "lora-e22", air_rate_bps: 2400 };
const E32: RadioProfile = { ...E220, kind: "lora-e32", air_rate_bps: 2400 };
const HC12: RadioProfile = { ...E220, kind: "hc12", air_rate_bps: 15000 };
const SIK: RadioProfile = {
  kind: "sik",
  baud: 57600,
  air_rate_bps: 64000,
  period_ms: 100,
  link_ms: 50,
};
const RYLR998: RadioProfile = {
  kind: "lora-rylr998",
  baud: 115200,
  period_ms: 500,
};
const SX1276: RadioProfile = {
  kind: "lora-sx1276",
  baud: 115200,
  period_ms: 200,
};

/** Radio links that one schematic part can stand for. */
export const RADIO_CHOICES: Record<string, RadioProfile[]> = {
  LoRa: [
    { kind: "lora-uart", baud: 9600, period_ms: 500 },
    E220,
    E22,
    E32,
    RYLR998,
    { kind: "lora-sx1262", baud: 115200, period_ms: 200 },
    SX1276,
  ],
  XBee: [
    { kind: "xbee3-802154", api: 1, baud: 115200, period_ms: 100 },
    { kind: "xbee3-zigbee", api: 2, baud: 115200, period_ms: 100 },
  ],
};

export const RADIO_NAMES: Record<RadioProfile["kind"], string> = {
  "lora-uart": "UART",
  "lora-e220": "EBYTE E220-900T22S",
  "lora-e22": "EBYTE E22-900T22S",
  "lora-e32": "EBYTE E32-433T20D",
  hc12: "HC-12",
  sik: "SiK Telemetry Radio",
  "lora-rylr998": "REYAX RYLR998",
  "lora-sx1262": "SX1262 SPI",
  "lora-sx1276": "SX1276 SPI",
  "xbee3-802154": "IEEE 802.15.4",
  "xbee3-zigbee": "Zigbee",
};

export type ModuleGroup = "GPS" | "무선" | "전원" | "기타";
type Module = Pick<CircuitPart, "model" | "role"> & {
  group: ModuleGroup;
  /** From the makers' pages. Korean text, translated when shown. */
  rating: string;
  radio?: RadioProfile;
};

/** Modules that can be listed without a schematic. */
export const MODULES: Module[] = [
  {
    group: "GPS",
    model: "Holybro M10 GPS",
    role: "gps",
    rating: "UART 115200 baud · NMEA 5 Hz · 전원 4.7–5.2 V · 200 mA 미만",
  },
  {
    group: "GPS",
    model: "NEO-M9N",
    role: "gps",
    rating: "UART 38400 baud · NMEA 1 Hz · 칩 전원 2.7–3.6 V",
  },
  {
    group: "GPS",
    model: "NEO-M8N",
    role: "gps",
    rating: "UART 9600 baud · NMEA 1 Hz · 칩 전원 2.7–3.6 V",
  },
  {
    group: "GPS",
    model: "NEO-6M",
    role: "gps",
    rating: "UART 9600 baud · NMEA 1 Hz · 칩 전원 2.7–3.6 V",
  },
  {
    group: "무선",
    model: "E220-900T22S",
    role: "radio",
    radio: E220,
    rating:
      "UART 9600 baud · 무선 2.4 kbps · 기본 873.125 MHz · 22 dBm · 전원 3.0–5.5 V. 기본 주파수는 국내 비면허 대역(917–923.5 MHz) 밖이므로 채널을 67–73으로 바꾸세요.",
  },
  {
    group: "무선",
    model: "E22-900T22S",
    role: "radio",
    radio: E22,
    rating:
      "UART 9600 baud · 무선 2.4 kbps · 기본 868.125 MHz · 22 dBm. 기본 주파수는 국내 비면허 대역(917–923.5 MHz) 밖이므로 채널을 67–73으로 바꾸세요.",
  },
  {
    group: "무선",
    model: "E32-433T20D",
    role: "radio",
    radio: E32,
    rating:
      "UART 9600 baud · 무선 2.4 kbps · 410–441 MHz(기본 433 MHz) · 20 dBm. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.",
  },
  {
    group: "무선",
    model: "HC-12",
    role: "radio",
    radio: HC12,
    rating:
      "UART 9600 baud · 무선 15 kbps · 기본 433.4 MHz · 20 dBm · 전원 3.2–5.5 V. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.",
  },
  {
    group: "무선",
    model: "Holybro SiK V3",
    role: "radio",
    radio: SIK,
    rating:
      "UART 57600 baud · 무선 64 kbps · 433 또는 915 MHz · 20 dBm · 전원 5 V. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.",
  },
  {
    group: "무선",
    model: "RFM95W",
    role: "radio",
    radio: SX1276,
    rating: "SX1276 SPI · 868/915 MHz · 최대 20 dBm · 전원 1.8–3.7 V",
  },
  {
    group: "무선",
    model: "RYLR998",
    role: "radio",
    radio: RYLR998,
    rating: "",
  },
  { group: "무선", model: "XBee", role: "radio", rating: "" },
  {
    group: "무선",
    model: "nRF24L01+",
    role: "other",
    rating: "SPI · 2.4 GHz · 0.25–2 Mbps · 최대 0 dBm · 전원 1.9–3.6 V",
  },
  {
    group: "전원",
    model: "LM2596",
    role: "power",
    rating: "입력 4.5–40 V · 출력 최대 3 A · 5 V 출력은 입력 7 V 이상 필요",
  },
  {
    group: "전원",
    model: "MP1584",
    role: "power",
    rating: "입력 4.5–28 V · 출력 최대 3 A",
  },
  {
    group: "전원",
    model: "XL4015",
    role: "power",
    rating: "입력 8–36 V · 출력 최대 5 A",
  },
  {
    group: "전원",
    model: "LM7805",
    role: "power",
    rating:
      "출력 5 V · 최대 1.5 A · 입력 최대 35 V. 입력이 출력보다 2 V쯤 높아야 하고, 남는 전압은 열이 됩니다.",
  },
  {
    group: "전원",
    model: "AMS1117",
    role: "power",
    rating:
      "출력 최대 1 A · 입력 최대 15 V. 입력이 출력보다 1.3 V 이상 높아야 합니다.",
  },
  {
    group: "기타",
    model: "BNO055",
    role: "other",
    rating: "9축 자세 센서 · I²C 또는 UART · 자세 100 Hz · 칩 전원 2.4–3.6 V",
  },
  { group: "기타", model: "EBIMU", role: "other", rating: "" },
  {
    group: "기타",
    model: "W25Q128",
    role: "other",
    rating: "플래시 메모리 16 MB · SPI · 전원 2.7–3.6 V",
  },
  {
    group: "기타",
    model: "MB85RC256V",
    role: "other",
    rating: "FRAM 32 KB · I²C · 전원 2.7–5.5 V",
  },
  { group: "기타", model: "microSD", role: "other", rating: "" },
];
export const MODULE_GROUPS: ModuleGroup[] = ["GPS", "무선", "전원", "기타"];

/** Ratings of a part. A plain "LoRa" part takes them from its chosen radio. */
export function ratingOf(circuit: Circuit, { model }: CircuitPart): string {
  const kinds = circuit.radios
    .map((r) => r.kind)
    .filter((kind) => RADIO_CHOICES.LoRa.some((r) => r.kind === kind));
  const module = MODULES.find((m) =>
    model === "LoRa"
      ? m.model !== "RFM95W" && m.radio && kinds.includes(m.radio.kind)
      : m.model === model,
  );
  return module?.rating ?? "";
}

export function addModule(
  circuit: Circuit | null | undefined,
  { model, role, radio }: Module,
): Circuit {
  const base: Circuit = circuit ?? {
    filename: "modules",
    format: "manual",
    net_count: 0,
    parts: [],
    radios: [],
    notes: [],
  };
  const used = new Set(base.parts.map((p) => p.reference));
  let reference = model;
  for (let n = 2; used.has(reference); n++) reference = `${model} (${n})`;
  const listed = base.radios.some((r) => r.kind === radio?.kind);
  return {
    ...base,
    parts: [
      ...base.parts,
      { reference, model, role, signals: [], added: true },
    ],
    radios: radio && !listed ? [...base.radios, radio] : base.radios,
  };
}

/** Radio kinds that belong to a part of this model. */
function kindsOf(model: string) {
  const own = MODULES.find((m) => m.model === model)?.radio;
  return (own ? [own] : (RADIO_CHOICES[model] ?? [])).map((r) => r.kind);
}

/** Null when nothing is left, which removes the circuit from the design. */
export function removeModule(
  circuit: Circuit,
  reference: string,
): Circuit | null {
  const removed = circuit.parts.find((p) => p.reference === reference);
  const parts = circuit.parts.filter((p) => p !== removed);
  if (!removed || !parts.length) return null;
  const needed = new Set(parts.flatMap((p) => kindsOf(p.model)));
  const own = new Set(kindsOf(removed.model));
  return {
    ...circuit,
    parts,
    radios: circuit.radios.filter(
      (r) => !own.has(r.kind) || needed.has(r.kind),
    ),
  };
}

/** Replace the link of one radio family and keep the others. */
export function chooseRadio(circuit: Circuit, model: string, kind: string) {
  const choices = RADIO_CHOICES[model] ?? [];
  const selected = choices.find((r) => r.kind === kind);
  const others = circuit.radios.filter(
    (r) => !choices.some((c) => c.kind === r.kind),
  );
  return selected ? [...others, selected] : others;
}
