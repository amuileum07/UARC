import type { Circuit, CircuitPart, Mcu, McuRadio, McuSettings } from "./types";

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

export type Site = NonNullable<McuSettings["site"]>;
type GpsModel = NonNullable<McuSettings["gps_model"]>;
type RadioModel = NonNullable<McuRadio["model"]>;
type Rate = NonNullable<McuRadio["baud"]>;

/** Serial modules of the virtual board with the speed they ship with. */
export const MCU_GPS: Record<GpsModel, { name: string; baud: number }> = {
  m10: { name: "Holybro M10 GPS", baud: 115200 },
  m9n: { name: "NEO-M9N", baud: 38400 },
  m8n: { name: "NEO-M8N", baud: 9600 },
  neo6m: { name: "NEO-6M", baud: 9600 },
};
type Range = { min: number; max: number; ships: number };
/** What each radio lets its user set, with the values it ships with. */
export type RadioInfo = {
  name: string;
  baud: Rate;
  /** M0, M1 and AUX. */
  pins?: true;
  /** A SET pin that opens the command mode. It is kept as M0. */
  set?: true;
  /** Pins of a chip on the SPI bus, which has no serial port. */
  spi?: { [K in SpiPin]?: string };
  channel?: Range;
  network?: Range;
  airRates?: number[];
  airRate?: number;
  key?: true;
  address?: true;
  fixed?: true;
  /** 64-bit addresses and API frames. Its numbers are written in base 16. */
  xbee?: true;
  /** One module forms the network, and the others join it. */
  zigbee?: true;
};
export type SpiPin =
  | "cs_pin"
  | "irq_pin"
  | "irq2_pin"
  | "reset_pin"
  | "busy_pin"
  | "ce_pin";
const EBYTE_RATES = [300, 1200, 2400, 4800, 9600, 19200, 38400, 62500];
const XBEE = {
  baud: 9600,
  channel: { min: 0x0b, max: 0x1a, ships: 0x0c },
  network: { min: 0, max: 0xffff, ships: 0x3332 },
  key: true,
  address: true,
  xbee: true,
} as const;
const ZIGBEE = {
  baud: 9600,
  network: { min: 0, max: 0xffff, ships: 0 },
  key: true,
  xbee: true,
  zigbee: true,
} as const;
const NRF24 = {
  baud: 9600,
  spi: { cs_pin: "CSN", ce_pin: "CE", irq_pin: "IRQ" },
} as const;
export const MCU_RADIOS: Record<RadioModel, RadioInfo> = {
  e220: {
    name: "E220-900T22S",
    baud: 9600,
    pins: true,
    channel: { min: 0, max: 80, ships: 23 },
    airRates: EBYTE_RATES.slice(2),
    airRate: 2400,
    key: true,
    address: true,
    fixed: true,
  },
  e22: {
    name: "E22-900T22S",
    baud: 9600,
    pins: true,
    channel: { min: 0, max: 80, ships: 18 },
    network: { min: 0, max: 255, ships: 0 },
    airRates: EBYTE_RATES,
    airRate: 2400,
    key: true,
    address: true,
    fixed: true,
  },
  e32: {
    name: "E32-433T20D",
    baud: 9600,
    pins: true,
    channel: { min: 0, max: 31, ships: 23 },
    airRates: EBYTE_RATES.slice(0, 6),
    airRate: 2400,
    address: true,
    fixed: true,
  },
  hc12: {
    name: "HC-12",
    baud: 9600,
    set: true,
    channel: { min: 1, max: 100, ships: 1 },
  },
  sik: {
    name: "Holybro SiK V3",
    baud: 57600,
    network: { min: 0, max: 499, ships: 25 },
    airRates: [
      4000, 8000, 16000, 19000, 24000, 32000, 48000, 64000, 96000, 128000,
      192000, 250000,
    ],
    airRate: 64000,
  },
  xbee3: { name: "XBee 3", ...XBEE },
  xbee3pro: { name: "XBee 3 PRO", ...XBEE },
  xbee3zb: { name: "XBee 3 (Zigbee)", ...ZIGBEE },
  xbee3prozb: { name: "XBee 3 PRO (Zigbee)", ...ZIGBEE },
  rylr998: {
    name: "RYLR998",
    baud: 115200,
    channel: { min: 820000, max: 960000, ships: 915000 },
    network: { min: 0, max: 18, ships: 18 },
    key: true,
    address: true,
  },
  sx1276: {
    name: "RFM95W / SX1276 (SPI)",
    baud: 9600,
    spi: {
      cs_pin: "NSS",
      irq_pin: "DIO0",
      irq2_pin: "DIO1",
      reset_pin: "RST",
    },
  },
  sx1262: {
    name: "SX1262 (SPI)",
    baud: 9600,
    spi: {
      cs_pin: "NSS",
      irq_pin: "DIO1",
      busy_pin: "BUSY",
      reset_pin: "RST",
    },
  },
  nrf24: { name: "nRF24L01+ (SPI)", ...NRF24 },
  nrf24pa: { name: "nRF24L01+ PA+LNA (SPI)", ...NRF24 },
};
export const MAX_RADIOS = 3;
/** Pins that sketches of each board mostly select a chip with. */
const USUAL_PINS: Record<McuSettings["board"], number[]> = {
  teensy41: [10, 9, 37, 36],
  teensy40: [10, 9, 6, 5],
  esp32s3: [10, 9, 14, 21],
  esp32: [5, 4, 15, 27],
  pico: [17, 20, 21, 22],
};

/** The WiFi address that the backend gives a board without one of its own. */
export function baseMac({ id, mac }: Pick<McuSettings, "id" | "mac">) {
  const tail = id.slice(0, 6).toUpperCase();
  return (
    mac ??
    `24:0A:C4:${tail.slice(0, 2)}:${tail.slice(2, 4)}:${tail.slice(4, 6)}`
  );
}
/** SH and SL of an XBee without a serial number of its own. */
export function xbeeSerial(id: string, index: number) {
  return `0013A200${id.slice(index, index + 8).toUpperCase()}`;
}
/** Hexadecimal text of any usual spelling as bare digits, or null. */
export function parseHex(text: string, digits: number): string | null {
  const bare = text
    .trim()
    .replace(/^0x/i, "")
    .replace(/[\s:-]/g, "")
    .toUpperCase();
  return /^[0-9A-F]+$/.test(bare) && bare.length <= digits
    ? bare.padStart(digits, "0")
    : null;
}
/** "24:0A:C4:12:34:56", or null when it is not the address of one board. */
export function parseMac(text: string): string | null {
  const digits = text.replace(/[^0-9a-f]/gi, "");
  const bare = digits.length === 12 ? parseHex(text, 12) : null;
  if (!bare || Number.parseInt(bare.slice(0, 2), 16) & 1) return null;
  return bare.match(/../g)?.join(":") ?? null;
}

export const EBIMU_BAUDS = [
  9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600,
] as const;

/** Change the module and take over the speed that it ships with. */
export function chooseGps(settings: McuSettings, model: string): McuSettings {
  if (!Object.hasOwn(MCU_GPS, model)) return settings;
  const gps_model = model as GpsModel;
  return { ...settings, gps_model, gps_baud: MCU_GPS[gps_model].baud };
}
/** Every pin that a module or signal of this board already uses. */
function usedPins(settings: McuSettings, except?: McuRadio) {
  const { deploy_pins, main_pins, battery_pins, radios, ...rest } = settings;
  const single = Object.entries({ ...rest }).filter(([k]) =>
    k.endsWith("_pin"),
  );
  return [
    ...(deploy_pins ?? []),
    ...(main_pins ?? []),
    ...(battery_pins ?? []),
    ...single.map(([, pin]) => pin),
    ...(radios ?? [])
      .filter((r) => r !== except)
      .flatMap((r) => Object.entries(r))
      .flatMap(([k, pin]) => (k.endsWith("_pin") ? [pin] : [])),
  ];
}
/** Another module in the same place. Its settings start as they ship. */
export function chooseMcuRadio(
  settings: McuSettings,
  radio: McuRadio,
  model: string,
): McuRadio {
  if (!Object.hasOwn(MCU_RADIOS, model)) return radio;
  const next = model as RadioModel;
  const { baud, pins, spi } = MCU_RADIOS[next];
  if (spi) {
    // The chip needs these pins to work at all, so start with the usual ones.
    const used = usedPins(settings, radio);
    const free = USUAL_PINS[settings.board].filter((p) => !used.includes(p));
    const cs_pin = radio.cs_pin ?? free.shift() ?? null;
    const kept = Object.keys(spi).map((k) => [k, radio[k as SpiPin] ?? null]);
    return {
      ...Object.fromEntries(kept),
      model: next,
      baud,
      cs_pin,
      ...("ce_pin" in spi && {
        ce_pin: radio.ce_pin ?? free.find((p) => p !== cs_pin) ?? null,
      }),
    };
  }
  const serial = radio.serial ?? freePort(settings);
  if (serial === null) return radio;
  const { m0_pin, m1_pin, aux_pin } = radio;
  return {
    serial,
    model: next,
    baud,
    ...(pins && { m0_pin, m1_pin, aux_pin }),
  };
}
/** One more radio, on the SPI bus when every serial port is in use. */
export function addMcuRadio(settings: McuSettings): McuSettings {
  const port = freePort(settings);
  const radio =
    port === null
      ? chooseMcuRadio(settings, {}, "sx1276")
      : { serial: port, model: "e220" as const, baud: 9600 as const };
  return { ...settings, radios: [...(settings.radios ?? []), radio] };
}

/** The first serial port that no module uses yet. */
export function freePort(settings: McuSettings): number | null {
  const used = [
    settings.gps_serial,
    settings.imu_serial,
    ...(settings.radios ?? []).map((r) => r.serial),
  ];
  for (let port = 1; port <= MCU_SERIAL_PORTS[settings.board]; port++)
    if (!used.includes(port)) return port;
  return null;
}

/** Another board. Only an ESP32 can meet a phone, and only the first has Bluetooth serial. */
export function chooseBoard(
  settings: McuSettings,
  board: McuSettings["board"],
): McuSettings {
  const { phone = "none" } = settings;
  const meets =
    phone === "spp" ? board === "esp32" : MCU_BOARDS[board].startsWith("ESP32");
  return { ...settings, board, ...(!meets && { phone: "none" as const }) };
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
  site: Site = "rocket",
): McuSettings {
  const label = MCU_BOARDS[board];
  const names = new Set(mcus.map((m) => m.settings.name));
  let name = label;
  for (let n = 2; names.has(name); n++) name = `${label} (${n})`;
  return { id, name, board, site };
}

/** The port of a part whose nets are RXn and TXn, as Teensy and ESP32 name them. */
function serialPort(
  board: McuSettings["board"],
  part: CircuitPart | undefined,
): number | null {
  if (!part || board === "pico") return null;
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
  const kinds = circuit?.radios.map((r) => r.kind) ?? [];
  // The name does not tell a PRO.
  if (part.model === "XBee")
    return kinds.includes("xbee3-zigbee") ? "xbee3zb" : "xbee3";
  if (part.model !== "LoRa") return keyOf(MCU_RADIOS, part.model);
  return (["e220", "e22", "e32"] as const).find((key) =>
    kinds.includes(`lora-${key}`),
  );
}

/** The radio chip of a part whose select pin the pin map names. */
function spiRadio(
  part: CircuitPart,
  pinOf: (part: CircuitPart, role: string) => number | null,
): McuRadio[] {
  const model = (
    {
      RFM95W: "sx1276",
      SX1276: "sx1276",
      SX1262: "sx1262",
      "nRF24L01+": "nrf24",
    } as const
  )[part.model];
  const cs_pin = pinOf(part, "cs");
  const ce_pin = pinOf(part, "ce");
  if (!model || cs_pin === null || (model === "nrf24" && ce_pin === null))
    return [];
  const irq2_pin = pinOf(part, "irq2");
  const irq_pin = pinOf(part, "irq") ?? (model === "sx1262" ? irq2_pin : null);
  return [
    {
      model,
      cs_pin,
      irq_pin,
      reset_pin: model === "nrf24" ? null : pinOf(part, "reset"),
      ...(model === "sx1276" && { irq2_pin }),
      ...(model === "sx1262" && { busy_pin: pinOf(part, "busy") }),
      ...(model === "nrf24" && { ce_pin }),
    },
  ];
}

/** Boards of the schematic that the list does not hold yet. */
export function schematicMcus(
  circuit: Circuit | null | undefined,
  mcus: Mcu[],
  site: Site = "rocket",
): Omit<McuSettings, "id">[] {
  if (!circuit) return [];
  const boards = circuit.parts.filter((p) => p.role === "board");
  return boards.flatMap((part) => {
    const board = boardKey(part.model);
    const listed = mcus.some(
      ({ settings }) =>
        settings.reference === part.reference &&
        settings.board === board &&
        (settings.site ?? "rocket") === site,
    );
    if (!board || listed) return [];
    // A pin map describes one board, so its pins belong to that board alone.
    const pins = boards.length === 1 ? (circuit.board_pins ?? []) : [];
    const wired = (match: (p: CircuitPart) => boolean) =>
      boards.length === 1
        ? circuit.parts.find((p) => match(p) && serialPort(board, p) !== null)
        : undefined;
    const pinOf = (p: CircuitPart, role: string, nth = 0) =>
      pins.filter(
        (pin) => pin.role === role && pin.part === p.reference && pin.pin <= 54,
      )[nth]?.pin ?? null;
    // A sensor may also have a select pin that only sets its I2C address.
    const selected = (p: CircuitPart | undefined, nth = 0) =>
      p?.signals.some((s) => /^(MOSI|MISO|SCK)\d*$/.test(s))
        ? pinOf(p, "cs", nth)
        : null;
    const only = (match: (p: CircuitPart) => boolean) => {
      const found = boards.length === 1 ? circuit.parts.filter(match) : [];
      return found.length === 1 ? found[0] : undefined;
    };
    const imu = only((p) => p.role === "imu");
    const gps = wired((p) => p.role === "gps");
    const radios: McuRadio[] = (boards.length === 1 ? circuit.parts : [])
      .flatMap((p): McuRadio[] => {
        const chip = spiRadio(p, pinOf);
        if (chip.length) return chip;
        const serial = serialPort(board, p);
        const model =
          radioModel(circuit, p) ?? (p.model === "LoRa" ? "e220" : undefined);
        if (serial === null || !model || MCU_RADIOS[model].spi) return [];
        return [{ serial, model, baud: MCU_RADIOS[model].baud }];
      })
      .filter(
        (r, i, all) =>
          r.serial == null || all.findIndex((o) => o.serial === r.serial) === i,
      )
      .slice(0, MAX_RADIOS);
    const attitude = wired((p) => p.model === "EBIMU");
    const memory =
      boards.length === 1 &&
      circuit.parts.some((p) => ["FRAM", "MB85RC256V"].includes(p.model));
    const gpsModel = keyOf(MCU_GPS, gps?.model) ?? "m10";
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
        site,
        reference: part.reference,
        deploy_pins: site === "ground" ? [] : of("deploy").slice(0, 8),
        arm_pin: (site === "rocket" && of("arm")[0]) || null,
        launch_pin: (site === "rocket" && of("launch")[0]) || null,
        gps_serial: serialPort(board, gps),
        gps_model: gpsModel,
        gps_baud: MCU_GPS[gpsModel].baud,
        radios,
        imu_serial: serialPort(board, attitude),
        fram_address: memory ? 0x50 : null,
        imu_cs_pin: selected(imu),
        gyro_cs_pin: imu?.model === "BMI088" ? selected(imu, 1) : null,
        baro_cs_pin: selected(only((p) => p.role === "barometer")),
        flash_cs_pin: selected(only((p) => p.model === "W25Q128")),
        battery_pins: of("battery").slice(0, 4),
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
