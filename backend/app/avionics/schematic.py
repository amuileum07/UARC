"""Read local netlists into a rocket design. No recursive file or hardware access."""

import argparse
import csv
import hashlib
import io
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from app.design_files import validate_design_file, write_design_file
from app.schemas import RocketDesign, SensorSuite
from app.schemas.circuit import BoardPin, Circuit, CircuitPart
from app.schemas.radio import RADIO_SETTINGS, TRANSPARENT
from app.sensor_presets import PRESETS, sensor_preset

MAX_FILE = 4 * 1024 * 1024
TOKEN = re.compile(r'\s+|[()]|"(?:\\.|[^"\\])*"|[^()\s"]+')
DEVICE_MODELS = {p.model: p for p in PRESETS}
BOARDS = {
    "TEENSY41": "Teensy 4.1",
    "TEENSY40": "Teensy 4.0",
    "ESP32S3": "ESP32-S3",
    "RP2040": "RP2040",
    "ESP32WROOM": "ESP32",
    "ESP32WROVER": "ESP32",
    "ESP32DEV": "ESP32",
}
# Pin map signals that a flight computer reads or drives for recovery.
PIN_ROLES = {
    "deploy": re.compile(r"FIRE|PYRO|DEPLOY|EJECT|CHUTE", re.I),
    "arm": re.compile(r"ARM", re.I),
    "launch": re.compile(r"LAUNCH|LIFT_?OFF", re.I),
    "battery": re.compile(r"BATT|VBAT", re.I),
}
# Control pins of chips on the SPI bus, from the signal name or the chip's own pin.
CHIP_PINS = {
    "cs": re.compile(r"(?<![A-Z])(?:N?CS[NB]?\d?|N?SS)(?![A-Z])", re.I),
    "ce": re.compile(r"(?<![A-Z])CE(?![A-Z])", re.I),
    "irq": re.compile(r"DIO0|(?<![A-Z])(?:IRQ|INT\d?)(?![A-Z])", re.I),
    "irq2": re.compile(r"DIO1", re.I),
    "reset": re.compile(r"(?<![A-Z])N?(?:RST|RESET)(?![A-Z])", re.I),
    "busy": re.compile(r"BUSY", re.I),
}
# Radio models, their link profile and the text that names them. The patterns see
# capital letters and digits only.
RADIOS = {
    "RFM95W": ("lora-sx1276", "RFM9[56]"),
    "SX1262": ("lora-sx1262", "SX1262"),
    "SX1276": ("lora-sx1276", "SX1276"),
    "RYLR998": ("lora-rylr998", "RYLR998"),
    "E220-900T22S": ("lora-e220", "E220900T22S"),
    "E220-900T22D": ("lora-e220", "E220900T22D"),
    "E22-900T22S": ("lora-e22", "E22900T22"),
    "E32-433T20D": ("lora-e32", "E32433T20"),
    # Not the HC12 inside logic parts such as the 74HC125.
    "HC-12": ("hc12", r"(?<!\d)HC12(?!\d)"),
    "Holybro SiK V3": ("sik", "SIK(?:TELEMETRY|RADIO|V3)"),
}
# Modules without a sensor preset or radio profile, in order of preference.
MODULES = (
    ("Holybro M10 GPS", "gps", "HOLYBRO(?:MICRO)?M10|M10GPS"),
    ("NEO-M9N", "gps", "NEOM9N"),
    ("NEO-M8N", "gps", "NEOM8N"),
    ("NEO-6M", "gps", "NEO6M"),
    ("GPS", "gps", "GPS|GNSS"),
    ("LM2596", "power", "LM2596"),
    ("MP1584", "power", "MP1584"),
    ("XL4015", "power", "XL4015"),
    ("LM7805", "power", r"(?<!\d)7805(?!\d)"),
    ("AMS1117", "power", "AMS1117"),
    ("nRF24L01+", "other", "NRF24L01"),
    ("BNO055", "other", "BNO055"),
    ("EBIMU", "other", "EBIMU"),
    ("W25Q128", "other", "W25Q128"),
    ("MB85RC256V", "other", "MB85RC256"),
    ("FRAM", "other", "FRAM"),
    ("microSD", "other", "MICROSD|SDCARD|TFCARD"),
)
SIGNAL = re.compile(r"(?:SDA|SCL|SCK|MISO|MOSI|NSS|CS|RX|TX|UART|DIO|BUSY|INT)\d*$")


@dataclass
class Netlist:
    components: dict[str, str] = field(default_factory=dict)
    nets: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    names: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    pins: list[BoardPin] = field(default_factory=list)

    def add(self, ref: str, value: str):
        ref = ref.strip()
        if not ref or len(ref) > 128 or len(value) > 2048:
            raise ValueError("회로도 부품 이름이 없거나 너무 깁니다.")
        if ref in self.components and self.components[ref] != value:
            raise ValueError(f"중복된 회로도 참조 번호 {ref}")
        self.components[ref] = value

    def connect(self, ref: str, net: str):
        if not ref or not net or len(net) > 512:
            raise ValueError("회로도 연결 이름이 잘못되었습니다.")
        self.names.add(net)
        if len(self.names) > 50000:
            raise ValueError("연결망은 50,000개까지 지원합니다.")
        label = net.rsplit("/", 1)[-1].upper()
        if SIGNAL.fullmatch(label):
            self.nets[ref].add(label)


def _tel(text: str) -> Netlist:
    parsed = Netlist()
    section = ""
    for raw in re.sub(r",[ \t]*\r?\n", " ", text).splitlines():
        line = raw.strip()
        if line.startswith("$"):
            section = line
            continue
        if section not in ("$PACKAGES", "$NETS") or not line:
            continue
        head, sep, tail = line.partition(";")
        if not sep:
            raise ValueError("TEL 부품 또는 연결 목록의 구분자를 확인하세요.")
        if section == "$PACKAGES":
            for ref in tail.split():
                parsed.add(ref, head.replace("!", " "))
        else:
            for token in tail.split():
                ref, dot, _ = token.rpartition(".")
                if dot:
                    parsed.connect(ref, head.strip().strip("'"))
    if not parsed.components or not parsed.names:
        raise ValueError("TEL 파일에 PACKAGES와 NETS가 모두 필요합니다.")
    return parsed


def _tree(text: str) -> list:
    # Bounded iterative reader. Symbols are data, never evaluated.
    root = []
    stack = [root]
    pos = 0
    for _ in range(350000):
        if pos == len(text):
            break
        token = TOKEN.match(text, pos)
        if not token:
            raise ValueError("KiCad 문자열을 닫아 주세요.")
        pos = token.end()
        part = token.group()
        if part.isspace():
            continue
        if part == "(":
            if len(stack) >= 64:
                raise ValueError("KiCad 중첩 한도를 초과했습니다.")
            child = []
            stack[-1].append(child)
            stack.append(child)
        elif part == ")":
            if len(stack) == 1:
                raise ValueError("KiCad 괄호가 맞지 않습니다.")
            stack.pop()
        else:
            stack[-1].append(part[1:-1] if part.startswith('"') else part)
    if (
        pos != len(text)
        or len(stack) != 1
        or len(root) != 1
        or not isinstance(root[0], list)
        or not root[0]
    ):
        raise ValueError("KiCad 문서 형식이나 크기를 확인하세요.")
    return root[0]


def _nodes(item: list, name: str):
    return (
        child
        for child in item
        if isinstance(child, list) and child and child[0] == name
    )


def _field(node: list, name: str) -> str:
    item = next(_nodes(node, name), [])
    return item[1] if len(item) > 1 and isinstance(item[1], str) else ""


def _kicad(text: str) -> Netlist:
    tree = _tree(text)
    result = Netlist()
    if tree[0] == "kicad_sch":
        for symbol in _nodes(tree, "symbol"):
            if _field(symbol, "dnp") == "yes" or _field(symbol, "in_bom") == "no":
                continue
            props = {
                p[1]: p[2]
                for p in _nodes(symbol, "property")
                if len(p) >= 3 and isinstance(p[1], str) and isinstance(p[2], str)
            }
            if ref := props.get("Reference"):
                result.add(
                    ref,
                    " ".join(
                        [
                            props.get("Value", ""),
                            _field(symbol, "lib_id"),
                            props.get("MPN", ""),
                        ]
                    ),
                )
        result.notes.append(
            "현재 시트의 배치 부품만 읽었습니다. 신호 연결은 내보낸 NET 또는 XML에서 확인하세요."
        )
        if next(_nodes(tree, "sheet"), None):
            result.notes.append(
                "하위 시트가 있습니다. 전체 회로를 적용하려면 통합 넷리스트를 사용하세요."
            )
    elif tree[0] == "export":
        for group in _nodes(tree, "components"):
            for item in _nodes(group, "comp"):
                result.add(_field(item, "ref"), _field(item, "value"))
        for group in _nodes(tree, "nets"):
            for net in _nodes(group, "net"):
                for node in _nodes(net, "node"):
                    result.connect(_field(node, "ref"), _field(net, "name"))
    else:
        raise ValueError("KiCad 회로도 또는 넷리스트가 필요합니다.")
    return result


def _xml(text: str) -> Netlist:
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("외부 선언을 포함한 XML은 읽지 않습니다.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("KiCad XML 형식 오류") from exc
    if root.tag != "export":
        raise ValueError("KiCad export 형식이 필요합니다.")
    parsed = Netlist()
    for part in root.findall("./components/comp"):
        parsed.add(part.get("ref", ""), part.findtext("value") or "")
    for net in root.findall("./nets/net"):
        for node in net.findall("node"):
            parsed.connect(node.get("ref", ""), net.get("name", ""))
    return parsed


def _pins(text: str) -> Netlist:
    rows = csv.reader(io.StringIO(text))
    header = next(rows, [])
    if len(header) < 3 or not re.search(r"net|신호", header[1], re.I):
        raise ValueError("핀·신호명·모듈 열을 가진 핀맵 CSV가 필요합니다.")
    parsed = Netlist()
    # Alone, "ESP32" is also the start of other chips' names, so say which it is.
    plain = re.search(r"\bESP32\b(?![- ]?[SCHP]\d)", header[0], re.I)
    parsed.add("Board", "ESP32-DEV" if plain else header[0])
    for row in rows:
        number = re.match(r"\s*(?:D|GPIO|GP|IO)(\d{1,2})\b", row[0] if row else "")
        signal = row[1].strip() if len(row) > 1 else ""
        role = next((k for k, name in PIN_ROLES.items() if name.search(signal)), None)
        part = row[2].strip() if len(row) > 2 else ""
        if part in ("", "-") or len(part) > 128:
            part = None
        if part and signal and not role:
            words = " ".join((signal, *row[3:4]))
            role = next(
                (k for k, name in CHIP_PINS.items() if name.search(words)), None
            )
        else:
            part = None
        if number and role and len(signal) <= 128 and len(parsed.pins) < 32:
            parsed.pins.append(
                BoardPin(signal=signal, pin=int(number[1]), role=role, part=part)
            )
        if len(row) >= 3 and row[1].strip() and row[2].strip() not in ("", "-"):
            label = row[2].strip()
            parsed.add(label, label)
            parsed.connect(label, row[1].strip())
    return parsed


def _key(text: str) -> str:
    return re.sub("[^A-Z0-9]", "", text.upper())


def _recognize(ref: str, value: str, signals: list[str]):
    text = _key(value) + " " + _key(ref)
    models = [
        model
        for model in DEVICE_MODELS
        if _key(model) in text or (model.startswith("MS5611") and "MS5611" in text)
    ]
    if len(models) > 1:
        return "other", " / ".join(models), None
    if models:
        model = models[0]
        role = "barometer" if DEVICE_MODELS[model].kind == "barometer" else "imu"
        return role, model, None
    radios = [m for m, (_, names) in RADIOS.items() if re.search(names, text)]
    if len({RADIOS[model][0] for model in radios}) > 1:
        return "radio", "LoRa", None
    if radios:
        return "radio", radios[0], RADIOS[radios[0]][0]
    if "XBEE" in text:
        modes = [name for name in ("zigbee", "802154") if name.upper() in text]
        return "radio", "XBee", "xbee3-" + modes[0] if len(modes) == 1 else None
    if "LORA" in text:
        uart = any(s.startswith("RX") and "TX" + s[2:] in signals for s in signals)
        return "radio", "LoRa", ("lora-uart" if uart else None)
    for model, name in BOARDS.items():
        if model in text:
            return "board", name, None
    for name, role, names in MODULES:
        if re.search(names, text):
            return role, name, None
    return None


def read_circuit(path: Path) -> Circuit:
    fmt = path.suffix.lower().lstrip(".")
    readers = {
        "net": _kicad,
        "kicad_sch": _kicad,
        "tel": _tel,
        "xml": _xml,
        "csv": _pins,
    }
    if fmt not in readers or not path.is_file():
        raise ValueError("TEL, KiCad 회로도·넷리스트, XML 또는 핀맵 CSV를 선택하세요.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE or b"\0" in raw:
        raise ValueError("회로 파일은 4 MiB 이하의 텍스트여야 합니다.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    if fmt == "net" and text.lstrip().startswith("<"):
        fmt = "xml"
    netlist = readers[fmt](text)
    parts = []
    notes = netlist.notes
    radios = {}
    for ref, value in netlist.components.items():
        signals = sorted(netlist.nets.get(ref, ()))
        match = _recognize(ref, value, signals)
        if not match:
            continue
        role, model, kind = match
        if len(parts) >= 128:
            raise ValueError("인식 장치는 128개까지 지원합니다.")
        parts.append(
            CircuitPart(reference=ref, model=model, role=role, signals=signals)
        )
        if kind:
            settings = {"kind": kind}
            if kind.startswith("xbee3"):
                settings.update(
                    api=2 if kind.endswith("zigbee") else 1, period_ms=100, link_ms=10
                )
            elif kind == "lora-rylr998":
                settings.update(period_ms=500, baud=115200)
            elif kind == "sik":
                settings.update(period_ms=100)
            elif kind in TRANSPARENT:
                settings.update(period_ms=500, baud=9600)
            radios[kind] = RADIO_SETTINGS.validate_python(settings)
            if kind == "lora-uart":
                notes.append(
                    "LoRa의 TX/RX 쌍을 확인해 투명 UART로 가정했습니다. 모듈과 속도를 확인하세요."
                )
        elif role == "radio":
            notes.append(f"{ref}의 통신 규격이 불분명해 자동 선택하지 않았습니다.")
        elif role == "other":
            notes.append(
                f"{model} 모델은 장치 목록에만 표시하며 기존 센서 설정을 유지합니다."
            )
    if not parts:
        raise ValueError("지원 부품을 찾지 못해 설계를 변경하지 않았습니다.")
    for role in ("barometer", "imu"):
        choices = [p for p in parts if p.role == role]
        if len(choices) > 1:
            notes.append(
                f"{role} 후보가 여러 개입니다. 기존 값을 유지하므로 센서 설정에서 선택하세요."
            )
        elif choices and any(
            s.startswith(("MOSI", "MISO", "SCK")) for s in choices[0].signals
        ):
            notes.append(
                f"{choices[0].model}의 SPI 배선을 확인하세요. 스케치 시험은 MCU 설정에 CS 핀을 넣으면 SPI로 읽고, 비행용 어댑터는 I²C 전용입니다."
            )
    return Circuit(
        filename=path.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        format=fmt,
        parts=parts,
        net_count=len(netlist.names),
        board_pins=netlist.pins,
        radios=list(radios.values()),
        notes=list(dict.fromkeys(notes)),
    )


def keep_added(old: Circuit | None, new: Circuit) -> Circuit:
    """Carry modules chosen by hand over to a schematic that does not name them."""
    models = {part.model for part in new.parts}
    kept = [p for p in old.parts if p.added and p.model not in models] if old else []
    if not kept:
        return new
    references = {part.reference for part in new.parts}
    if references & {part.reference for part in kept} or len(kept) > 128 - len(
        new.parts
    ):
        raise ValueError("직접 추가한 모듈을 삭제한 뒤 회로도를 다시 가져오세요.")
    kinds = {RADIOS[p.model][0] for p in kept if p.model in RADIOS}
    used = {radio.kind for radio in new.radios}
    radios = [r for r in old.radios if r.kind in kinds - used]
    return new.model_copy(
        update={"parts": [*new.parts, *kept], "radios": [*new.radios, *radios]}
    )


def apply_circuit(design: RocketDesign, circuit: Circuit) -> RocketDesign:
    updated = design.model_copy(deep=True)
    updated.circuit = keep_added(design.circuit, circuit)
    sensors = updated.flight.sensors
    values = sensors.model_dump() if sensors else {}
    for role, kinds in (
        ("imu", ("accelerometer", "gyroscope")),
        ("barometer", ("barometer",)),
    ):
        choices = [p.model for p in circuit.parts if p.role == role]
        if len(choices) != 1:
            continue
        for kind in kinds:
            current = getattr(sensors, kind, None)
            matches = DEVICE_MODELS[choices[0]].settings.preset_id
            if current and current.preset_id == matches:
                continue
            preset = sensor_preset(kind, matches).settings
            values[kind] = preset.model_copy(
                update={"position_m": current.position_m} if current else {}
            )
    if values:
        updated.flight.sensors = SensorSuite.model_validate(values)
    return updated


def apply_ground_circuit(design: RocketDesign, circuit: Circuit) -> RocketDesign:
    """Its sensors, if any, say nothing about the rocket."""
    if design.ground_station is None:
        raise ValueError("지상국을 먼저 추가하세요.")
    updated = design.model_copy(deep=True)
    station = updated.ground_station
    station.circuit = keep_added(station.circuit, circuit)
    return updated


def main():
    parser = argparse.ArgumentParser(prog="uarc --schematic", description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--design", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.design) != bool(args.output):
        parser.error("Supply both --design and --output to create a design.")
    try:
        circuit = read_circuit(args.file)
        if args.design:
            design = validate_design_file(args.design.read_bytes())
            write_design_file(
                args.output, apply_circuit(design, circuit).model_dump_json()
            )
        print(circuit.model_dump_json(indent=2))
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
