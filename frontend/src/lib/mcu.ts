import type { Circuit, CircuitPart, Mcu, McuSettings } from "./types";

export const MCU_BOARDS: Record<McuSettings["board"], string> = {
  teensy41: "Teensy 4.1",
  teensy40: "Teensy 4.0",
  esp32s3: "ESP32-S3",
  esp32: "ESP32",
  pico: "RP2040",
};

/** Hardware serial ports of each board, from Serial1. */
export const MCU_SERIAL_PORTS: Record<McuSettings["board"], number> = {
  teensy41: 8,
  teensy40: 7,
  esp32s3: 2,
  esp32: 2,
  pico: 2,
};

type GpsModel = NonNullable<McuSettings["gps_model"]>;
type RadioModel = NonNullable<McuSettings["lora_model"]>;

/** Serial modules of the virtual board with the speed they ship with. */
export const MCU_GPS: Record<GpsModel, { name: string; baud: number }> = {
  m10: { name: "Holybro M10 GPS", baud: 115200 },
  m9n: { name: "NEO-M9N", baud: 38400 },
  m8n: { name: "NEO-M8N", baud: 9600 },
  neo6m: { name: "NEO-6M", baud: 9600 },
};
export const MCU_RADIOS: Record<
  RadioModel,
  { name: string; baud: 9600 | 57600; pins: boolean }
> = {
  e220: { name: "E220-900T22S", baud: 9600, pins: true },
  e22: { name: "E22-900T22S", baud: 9600, pins: true },
  e32: { name: "E32-433T20D", baud: 9600, pins: true },
  hc12: { name: "HC-12", baud: 9600, pins: false },
  sik: { name: "Holybro SiK V3", baud: 57600, pins: false },
};

/** Change the module and take over the speed that it ships with. */
export function chooseGps(settings: McuSettings, model: string): McuSettings {
  if (!Object.hasOwn(MCU_GPS, model)) return settings;
  const gps_model = model as GpsModel;
  return { ...settings, gps_model, gps_baud: MCU_GPS[gps_model].baud };
}
export function chooseMcuRadio(
  settings: McuSettings,
  model: string,
): McuSettings {
  if (!Object.hasOwn(MCU_RADIOS, model)) return settings;
  const lora_model = model as RadioModel;
  const { baud, pins } = MCU_RADIOS[lora_model];
  const next = { ...settings, lora_model, lora_baud: baud };
  return pins
    ? next
    : { ...next, lora_m0_pin: null, lora_m1_pin: null, lora_aux_pin: null };
}

export function isMcuBoard(value: string): value is McuSettings["board"] {
  return Object.hasOwn(MCU_BOARDS, value);
}

function boardKey(model: string) {
  return Object.keys(MCU_BOARDS)
    .filter(isMcuBoard)
    .find((key) => MCU_BOARDS[key] === model);
}

export function newMcu(
  id: string,
  board: McuSettings["board"],
  mcus: Mcu[],
): McuSettings {
  const label = MCU_BOARDS[board];
  const names = new Set(mcus.map((m) => m.settings.name));
  let name = label;
  for (let n = 2; names.has(name); n++) name = `${label} (${n})`;
  return { id, name, board };
}

/** The Teensy port of a part whose nets are RXn and TXn. */
function serialPort(
  board: McuSettings["board"],
  part: CircuitPart | undefined,
): number | null {
  if (!part || !board.startsWith("teensy")) return null;
  const port = part.signals
    .map((signal) => Number(/^RX(\d)$/.exec(signal)?.[1]))
    .find((n) => part.signals.includes(`TX${n}`));
  return port && port <= MCU_SERIAL_PORTS[board] ? port : null;
}

function keyOf<K extends string>(
  table: Record<K, { name: string }>,
  name: string | undefined,
): K | undefined {
  return (Object.keys(table) as K[]).find((key) => table[key].name === name);
}

/** The virtual radio of a part. A plain "LoRa" part follows its chosen link. */
function radioModel(circuit: Circuit | null | undefined, part: CircuitPart) {
  if (part.model.startsWith("E220")) return "e220";
  if (part.model !== "LoRa") return keyOf(MCU_RADIOS, part.model);
  const kinds = circuit?.radios.map((r) => r.kind) ?? [];
  return (["e220", "e22", "e32"] as const).find((key) =>
    kinds.includes(`lora-${key}`),
  );
}

/** Boards of the schematic that the list does not hold yet. */
export function schematicMcus(
  circuit: Circuit | null | undefined,
  mcus: Mcu[],
): Omit<McuSettings, "id">[] {
  const boards = circuit?.parts.filter((p) => p.role === "board") ?? [];
  return boards.flatMap((part) => {
    const board = boardKey(part.model);
    const listed = mcus.some(
      ({ settings }) =>
        settings.reference === part.reference && settings.board === board,
    );
    if (!board || listed) return [];
    // A pin map describes one board, so its pins belong to that board alone.
    const pins = boards.length === 1 ? (circuit?.board_pins ?? []) : [];
    const wired = (match: (p: CircuitPart) => boolean) =>
      boards.length === 1
        ? circuit?.parts.find((p) => match(p) && serialPort(board, p) !== null)
        : undefined;
    const gps = wired((p) => p.role === "gps");
    const radio = wired(
      (p) => p.model === "LoRa" || radioModel(circuit, p) !== undefined,
    );
    const gpsModel = keyOf(MCU_GPS, gps?.model) ?? "m10";
    const loraModel = (radio && radioModel(circuit, radio)) ?? "e220";
    const of = (role: string) =>
      pins.filter((p) => p.role === role && p.pin <= 54).map((p) => p.pin);
    return [
      {
        // A pin map has no reference designator and calls its board "Board".
        name: (part.reference === "Board"
          ? part.model
          : `${part.model} · ${part.reference}`
        ).slice(0, 64),
        board,
        reference: part.reference,
        deploy_pins: of("deploy").slice(0, 8),
        arm_pin: of("arm")[0] ?? null,
        launch_pin: of("launch")[0] ?? null,
        gps_serial: serialPort(board, gps),
        gps_model: gpsModel,
        gps_baud: MCU_GPS[gpsModel].baud,
        lora_serial: serialPort(board, radio),
        lora_model: loraModel,
        lora_baud: MCU_RADIOS[loraModel].baud,
      },
    ];
  });
}

/** Pin numbers such as "40, D39". Null when the text is something else. */
export function parsePins(text: string): number[] | null {
  const items = text.split(/[\s,]+/).filter(Boolean);
  const pins = items.map((item) => /^(?:D|GPIO|GP|IO)?(\d{1,2})$/i.exec(item));
  if (pins.some((match) => !match)) return null;
  return pins.map((match) => Number(match?.[1]));
}
