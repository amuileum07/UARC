import type { Circuit, CircuitPart } from "./types";

export type RadioProfile = Circuit["radios"][number];

const E220: RadioProfile = {
  kind: "lora-e220",
  baud: 9600,
  air_rate_bps: 2400,
  period_ms: 500,
  link_ms: 50,
};
const RYLR998: RadioProfile = {
  kind: "lora-rylr998",
  baud: 115200,
  period_ms: 500,
};

/** Radio links that one schematic part can stand for. */
export const RADIO_CHOICES: Record<string, RadioProfile[]> = {
  LoRa: [
    { kind: "lora-uart", baud: 9600, period_ms: 500 },
    E220,
    RYLR998,
    { kind: "lora-sx1262", baud: 115200, period_ms: 200 },
    { kind: "lora-sx1276", baud: 115200, period_ms: 200 },
  ],
  XBee: [
    { kind: "xbee3-802154", api: 1, baud: 115200, period_ms: 100 },
    { kind: "xbee3-zigbee", api: 2, baud: 115200, period_ms: 100 },
  ],
};

export const RADIO_NAMES: Record<RadioProfile["kind"], string> = {
  "lora-uart": "UART",
  "lora-e220": "EBYTE E220-900T22S",
  "lora-rylr998": "REYAX RYLR998",
  "lora-sx1262": "SX1262 SPI",
  "lora-sx1276": "SX1276 SPI",
  "xbee3-802154": "IEEE 802.15.4",
  "xbee3-zigbee": "Zigbee",
};

/** Ratings from the makers' pages. Korean text, translated when shown. */
export const MODULE_RATINGS: Record<string, string> = {
  "Holybro M10 GPS":
    "UART 115200 baud · NMEA 5 Hz · 전원 4.7–5.2 V · 200 mA 미만",
  "E220-900T22S":
    "UART 9600 baud · 무선 2.4 kbps · 기본 873.125 MHz · 22 dBm · 전원 3.0–5.5 V. 기본 주파수는 국내 비면허 대역(917–923.5 MHz) 밖이므로 채널을 67–73으로 바꾸세요.",
  LM2596: "입력 4.5–40 V · 출력 최대 3 A · 5 V 출력은 입력 7 V 이상 필요",
};

/** Ratings of a part. A plain "LoRa" part takes them from its chosen radio. */
export function ratingOf(circuit: Circuit, { model }: CircuitPart): string {
  const chosen =
    model === "LoRa" && circuit.radios.some((r) => r.kind === "lora-e220");
  return MODULE_RATINGS[chosen ? "E220-900T22S" : model] ?? "";
}

type Module = Pick<CircuitPart, "model" | "role"> & { radio?: RadioProfile };

/** Modules that can be listed without a schematic. */
export const MODULES: Module[] = [
  { model: "Holybro M10 GPS", role: "gps" },
  { model: "E220-900T22S", role: "radio", radio: E220 },
  { model: "RYLR998", role: "radio", radio: RYLR998 },
  { model: "XBee", role: "radio" },
  { model: "LM2596", role: "power" },
];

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
