# Radio telemetry

The UARC source CLI can model a link, transmit a saved bench trace, send
samples during a paced test and capture packets at a ground station. These
commands carry **one-way telemetry**. No incoming radio frame can change
flight state, control a servo or request a recovery event.

For a board-free check of register transactions, UART frames and driver
responses, use the [native protocol replay](VIRTUAL_PROTOCOLS_KO.md).
It compiles the existing SPI bridge with RadioLib 7.4.0 and runs both
endpoints in memory. The regular simulation still models latency and loss
without compiling a driver.

## Choose an interface

| Configuration | Equipment and host interface | Address on send |
| --- | --- | --- |
| [lora-sx1262](../examples/radio/lora-sx1262.json) | ESP32-S3 USB bridge with SX1262 over SPI | Point-to-point LoRa |
| [lora-sx1276](../examples/radio/lora-sx1276.json) | ESP32-S3 USB bridge with SX1276 over SPI | Point-to-point LoRa |
| [lora-uart](../examples/radio/lora-uart.json) | Transparent UART radio pair passing CR/LF and ASCII unmodified | Set on modem |
| [lora-e220](../examples/radio/lora-e220.json) | EBYTE E220-900T22S in transparent mode | Set on modem |
| [lora-e22](../examples/radio/lora-e22.json) | EBYTE E22-900T22S in transparent mode | Set on modem |
| [lora-e32](../examples/radio/lora-e32.json) | EBYTE E32-433T20D in transparent mode | Set on modem |
| [hc12](../examples/radio/hc12.json) | HC-12 in its default FU3 mode | Set on modem |
| [sik](../examples/radio/sik.json) | SiK telemetry radio such as the Holybro V3 | Set on modem |
| [lora-rylr998](../examples/radio/lora-rylr998.json) | REYAX RYLR998 in AT command mode | Decimal 1–65535 |
| [xbee3-802154](../examples/radio/xbee3-802154.json) | Digi XBee 3 PRO with IEEE 802.15.4 firmware | 16 hex digits or a 4-digit short address |
| [xbee3-zigbee](../examples/radio/xbee3-zigbee.json) | Digi XBee 3 PRO with Zigbee firmware | 16 hex digits |

The two ends need matching air protocols, network settings and payload
formats. The SPI profiles use raw LoRa. LoRaWAN and cross-vendor modem
interoperability are outside this implementation. Choose a dedicated radio
port. The UARC flight-controller USB port has a separate protocol.

## Try a saved flight without hardware

From `backend/` use a completed [bench run](AVIONICS_BENCH.md) with its
original 5 ms `control.csv`. Every invocation takes a new output folder.

```powershell
$trace = 'build/bench-logic/control.csv'
$cfg = '../examples/radio/xbee3-802154.json'
uv run --locked uarc --radio simulate --config $cfg --input $trace --output build/radio-example
```

To record a new flight and simulate its downlink together, add
`--radio-config $cfg` to the bench command. With no radio port the model
runs after flight and opens no modem. The controller and link reports are
separate. A failed flight check can still produce a complete radio trace.

### Timing model

- The first packet is sampled at virtual launch. `period_ms` is an integer
  multiple of 5 from 20 through 60,000. Each due sample consumes a sequence
  number. No stationary warmup frames enter the radio stream.
- The simulator extracts the payload from the encoded transmit request
  and wraps it as a receiving modem would. It models one transmission at
  a time with no overlap. Serial time assumes ten bits per byte at `baud`
  at each end. Native USB timing may differ. `link_ms` adds an assumed
  delay. The UART and XBee examples use illustrative delays of 150 and 10 ms.
- The EBYTE, HC-12 and SiK profiles add the payload's time at `air_rate_bps`.
  The rated speed leaves out the preamble and header, so the real packet takes
  longer. A SiK pair also shares its air time between both directions.
- The two SPI profiles also estimate on-air time for a 32-byte LoRa packet,
  an explicit header, CRC and an eight-symbol preamble. The calculation
  follows [Semtech's SX1276 reference](https://github.com/Lora-net/LoRaMac-node/blob/master/src/radio/sx1276/sx1276.c#L1435-L1516).
  Choose spreading factor 7–12, bandwidth 125, 250 or 500 kHz and a
  `coding_rate` denominator of 5–8 for 4/5 through 4/8. For other modems the
  radio's packetization and retry times must be represented in `link_ms`.
- A sample due before the prior exchange finishes is marked `busy`. The
  configurable `loss_probability` and `seed` affect simulation only. The
  model does not infer RF range, interference, signal strength or measured
  packet delivery. The synthetic receiver never supplies real RSSI or SNR.

## Explicit radio connections

Use the same settings file at both ends. The following PowerShell example
uses preconfigured XBee modules. Start the ground receiver on its own
machine or port. Substitute your own ports and peer address. No serial
port or network address is read from a flight design.

```powershell
$cfg = '../examples/radio/xbee3-802154.json'
$rx = Read-Host 'Ground receiver port'
uv run --locked uarc --radio receive --config $cfg --port $rx --seconds 60 --output build/radio-rx
```

From the transmitting host, choose one of the following operations. Replay
uses the sample times from the trace. Live operation has one worker and a
single in-flight sample. It skips samples while the modem is occupied.

```powershell
$cfg = '../examples/radio/xbee3-802154.json'
$tx = Read-Host 'Transmitter port'
$peer = Read-Host 'Peer address'
uv run --locked uarc --radio send --config $cfg --input build/bench-logic/control.csv --port $tx --destination $peer --output build/radio-tx
uv run --locked uarc --verify-avionics ../examples/design.json --sensors ../examples/avionics-sensors.json --bench-dir build/usb-boards --realtime --radio-config $cfg --radio-port $tx --destination $peer --output build/bench-with-radio
```

A USB controller can also use `--board teensy41 --port $controller` in the
last command. The two port names must differ. A send failure or a missing
modem response stops the sender without waiting in the flight loop. The
sender waits up to five seconds for a module status when applicable. An
unconfirmed timeout ends the session to avoid reusing a late acknowledgement.

### XBee 3 PRO

Configure the matching firmware, network and serial speed on the radios
before connecting. UARC does not rewrite modem settings or join a network.
Set `api` to match AP=1 or AP=2 on the attached modem. The examples use
AP=1 for 802.15.4 and AP=2 for Zigbee. Both profiles support either value.
Use AO=0 for standard receive indications. The API processor handles escaped
bytes, length, checksum, frame IDs and fragmented reads.

Both protocols use 0x10 for 64-bit transmit requests, 0x90 for standard
reception and 0x8B for extended status. The IEEE 802.15.4 profile additionally
supports 0x01 short-address requests, 0x89 status and legacy 0x80/0x81
receive frames. See Digi's [802.15.4 request](https://docs.digi.com/resources/documentation/digidocs/90002273/reference/r_frame_0x10.htm),
[addressing modes](https://docs.digi.com/resources/documentation/digidocs/90002273/reference/r_addressing_modes.htm),
[802.15.4 receive options](https://docs.digi.com/resources/documentation/digidocs/90002273/reference/r_cmd_ao.htm),
[Zigbee request](https://docs.digi.com/resources/documentation/digidocs/90001539/reference/r_frame_0x10.htm)
and [API escaping](https://docs.digi.com/resources/documentation/digidocs/90001942-13/concepts/c_api_escaped_operating_mode.htm).

### LoRa UART and AT

For `lora-uart`, omit `--destination`. For `lora-rylr998` pass the peer
address on send. UARC uses `AT+SEND` and decodes `+OK`, `+ERR` and `+RCV`
according to the [REYAX command guide](https://reyax.com/upload/products_download/download_file/LoRa_AT_Command_RYLR998_RYLR498_EN.pdf#page=7).
Both use `UR1:` followed by the URL-safe Base64 packet. A transparent UART
includes a line terminator. Preconfigure the modem pair's radio parameters.
Other AT dialects require their own command adapter.

### LoRa SPI bridge

Use a **separate** ESP32-S3 DevKitC-1 for each USB/SPI endpoint. The
[bridge project](../backend/bench/lora_bridge) is independent of the
flight-controller image. It uses [RadioLib](https://github.com/jgromes/RadioLib)
7.4.0 and Arduino on espressif32 6.12.0. Build with PlatformIO from the
bridge directory using `pio run -e sx1262` or `pio run -e sx1276`. On Windows
copy this project to a short ASCII path if the toolchain fails to start.
The build creates an application image in `.pio/build/<environment>/firmware.bin`.

| Bridge signal | ESP32-S3 GPIO | SX1262 | SX1276 |
| --- | ---: | --- | --- |
| SPI clock / MOSI / MISO | 12 / 11 / 13 | SCK / MOSI / MISO | SCK / MOSI / MISO |
| Select | 10 | NSS | NSS |
| Interrupt | 4 | DIO1 | DIO0 |
| Reset | 5 | RESET | RESET |
| Auxiliary | 6 | BUSY | DIO1 |

These are project assignments. Check the module's actual wiring and
oscillator. For SX1262 the default `tcxo_v` of 0 selects XTAL. A DIO3 TCXO
requires its specified voltage. The SX1262 path uses RadioLib's DIO2 RF switch
control. The defaults do not cover every carrier board.

Start each session with a fresh bridge boot. Replace the XBee configuration
in the commands above with the matching SPI profile, omit `--destination`
and supply `--frequency-mhz` on both ends for your module and authorized
test setup. No frequency is selected at boot. The host checks the bridge's
chip identifier before sending the session role and radio parameters.
The firmware accepts only the 32-byte telemetry format with a valid CRC.
It has no flight, actuator or command-routing code.

## Packet and records

The compact UARC packet carries selected bench readings. It is independent
of the full dual-board avionics packet. Multi-byte payload fields are
little-endian. XBee API envelope fields follow Digi's byte order.

| Byte offset | Type | Content |
| ---: | --- | --- |
| 0 | 4 bytes | ASCII UR, type 1, fixed frame tag 0x14 (24 payload bytes before CRC) |
| 4 | uint32 | Sequence from zero, per run |
| 8 | int32 | Flight time in ms |
| 12 | 4 × uint8 | State, event, recovery reason, sensor status |
| 16 | 3 × float32 | Pressure in Pa, firmware barometric height in m and vertical speed in m/s |
| 28 | uint32 | CRC-32 of bytes 0–27 |

Open `radio.html` for a summary, `radio.csv` for individual records and
`radio.json` for settings and counts. Ground capture also writes
`received.jsonl` line by line, including host elapsed time and RSSI/SNR
when supplied. Use one receive session per run. Sequence gaps start after
the first packet per source and include skipped transmitter samples. Source
identity is unavailable on the raw SPI and transparent links.

`written` means the host wrote the serial bytes. `radio_ok` means the modem
reported success. Only `received` records show that the ground application
parsed a packet. CRC detects corruption and does not authenticate the sender.
See the [verification record](VALIDATION.md#radio-telemetry-2026-12-22).
