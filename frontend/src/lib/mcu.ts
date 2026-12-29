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
        ? serialPort(
            board,
            circuit?.parts.find(
              (p) => match(p) && serialPort(board, p) !== null,
            ),
          )
        : null;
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
        gps_serial: wired((p) => p.role === "gps"),
        lora_serial: wired(
          (p) => p.model.startsWith("E220") || p.model === "LoRa",
        ),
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
