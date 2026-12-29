# 회로도에서 비행 펌웨어 검증까지

**프로젝트 → 비행 설정 → 회로도 가져오기**에서 파일을 고른다. [예제 핀맵](../examples/avionics-pinmap.csv)을 열면 현재 로켓에 ICM-42688-P 가속도계·자이로, BMP390 기압계, PC 검증용 XBee 3 PRO Zigbee가 설정된다. 센서 설정에서 프리셋, 노이즈, 바이어스, 위치를 수정하고 `.uarc`로 저장한다. **회로 연결 해제**는 적용한 센서 설정을 유지한다.

일반 비행 계산은 설계의 센서 설정을 사용한다. 실제 제어 코드와 드라이버를 실행하려면 아래의 PC 비교를 실행한다. 원본 펌웨어와 실제 보드의 핀, 출력, 로켓 질량은 바뀌지 않는다.

## 가져오는 정보

| 파일 | 읽는 범위 |
| --- | --- |
| `.tel` | `$PACKAGES`, `$NETS`의 부품 참조와 신호 이름 |
| `.kicad_sch` | 현재 시트의 배치 부품, Value, MPN, 라이브러리 ID. DNP·BOM 제외 부품과 라이브러리 정의는 건너뛴다. |
| KiCad `.net` / `.xml` | export 형식의 부품과 넷 이름. 하위 시트를 합치거나 배선을 확인할 때 통합 넷리스트를 사용한다. |
| `.csv` | 첫 세 열을 핀, 신호명, 모듈로 읽는다. 첫 열의 제목에 보드 이름, 둘째 열 제목에 Net 또는 신호를 넣는다. |

파일은 4 MiB 이하의 UTF-8 또는 CP949 텍스트여야 한다. [KiCad 회로도 형식](https://dev-docs.kicad.org/en/file-formats/sexpr-schematic/)과 [KiCad 회로도 편집기 안내서](https://docs.kicad.org/9.0/en/eeschema/eeschema.html)를 참고했다. 다른 시트나 외부 파일을 따라가지 않는다. 이미지·PDF 변환과 전기적 연결 검사는 지원하지 않는다. 설계에는 파일명, SHA-256, 인식한 부품·신호, 통신 설정과 주의사항을 저장한다.

- IMU 또는 기압계가 한 개로 식별되면 해당 프리셋을 적용한다. 같은 모델의 사용자 수정값, 장착 위치와 시드는 보존한다. 후보가 여러 개이거나 없으면 해당 센서의 기존 설정을 유지한다. 처음 만든 설계라면 빠진 센서를 추가해야 한다.
- SX1262, SX1276, RFM95W, RYLR998, EBYTE E220-900T22S·T22D, E22-900T22, E32-433T20, HC-12, SiK, 규격이 적힌 XBee 3 PRO(IEEE 802.15.4 또는 Zigbee)를 인식한다. LoRa라는 이름과 같은 번호의 TX·RX 쌍만 있으면 투명 UART 9,600 baud로 가정한다. LoRa와 XBee는 화면에서 각각 방식을 바꾸거나 끌 수 있다. 기본 비행의 모의 통신에 적용되며 명시적인 `--radios` 폴더가 우선한다.
- 실제 `Netlist_Schematic1_2026-07-21.tel`에서 연결망 61개와 장치 5개를 인식했다. BMP581과 LoRa(TX8·RX8)를 반영해 정상 조건의 모의 수신 31/31을 확인했다. EBIMUV4, GPS, FRAM은 목록에만 표시한다. 이 예제의 MPU-9250은 불러오기 전 설계의 설정이다. LoRa의 실제 프로토콜과 속도도 별도로 확인해야 한다.

## 모듈 목록

회로도가 없어도 **모듈 추가**로 장치를 넣을 수 있다. 직접 추가한 모듈은 회로도를 다시 가져와도 남는다. 새 회로도에 같은 모델이 있으면 회로도의 것으로 바뀐다.

| 모듈 | 제조사 사양 | UARC에서 쓰는 곳 |
| --- | --- | --- |
| [Holybro M10 GPS](https://docs.holybro.com/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/overview) | UART 115200 baud, 5 Hz, 4.7–5.2 V, 200 mA 미만 | [MCU 펌웨어 시험](MCU_FIRMWARE_KO.md#gps와-무선-모듈-연결)의 가상 GPS |
| [u-blox NEO-M9N](https://content.u-blox.com/sites/default/files/NEO-M9N-00B_DataSheet_UBX-19014285.pdf) | UART 38400 baud, 1 Hz | 같은 시험의 가상 GPS |
| [NEO-M8N](https://content.u-blox.com/sites/default/files/NEO-M8-FW3_DataSheet_UBX-15031086.pdf), [NEO-6M](https://content.u-blox.com/sites/default/files/products/documents/NEO-6_DataSheet_%28GPS.G6-HW-09005%29.pdf) | UART 9600 baud, 1 Hz | 같은 시험의 가상 GPS |
| [EBYTE E220-900T22S](https://www.cdebyte.com/products/E220-900T22S) | UART 9600 baud, 무선 2.4 kbps, 850.125–930.125 MHz(기본 873.125), 22 dBm | 같은 시험의 가상 무선 모듈, [무선 모의시험](RADIO_TELEMETRY.md) |
| [EBYTE E22-900T22S](https://www.cdebyte.com/products/E22-900T22S) | UART 9600 baud, 무선 2.4 kbps, 850.125–930.125 MHz(기본 868.125), 22 dBm | 위와 같음 |
| [EBYTE E32-433T20D](https://www.cdebyte.com/products/E32-433T20D) | UART 9600 baud, 무선 2.4 kbps, 410–441 MHz(기본 433), 20 dBm | 위와 같음 |
| [HC-12](https://www.elecrow.com/download/HC-12.pdf) | UART 9600 baud, 무선 15 kbps, 기본 433.4 MHz, 20 dBm, 3.2–5.5 V | 위와 같음 |
| [Holybro SiK V3](https://docs.holybro.com/radio/sik-telemetry-radio-v3) | UART 57600 baud, [무선 64 kbps](https://ardupilot.org/copter/docs/common-configuring-a-telemetry-radio-using-mission-planner.html), 433·915 MHz, 20 dBm, 5 V | 위와 같음 |
| [RFM95W](https://cdn.sparkfun.com/assets/a/e/7/e/b/RFM95_96_97_98W.pdf) | SX1276 SPI, 최대 20 dBm, 1.8–3.7 V | 무선 모의시험 |
| [TI LM2596](https://www.ti.com/lit/gpn/lm2596) | 입력 4.5–40 V, 출력 최대 3 A. 5 V 출력은 입력 7 V 이상 | 사양만 표시. 전압과 전류는 계산하지 않음 |
| [MP1584](https://www.monolithicpower.com/en/products/power-management/switching-converters-controllers/step-down-buck/converters/mp1584.html), [XL4015](http://www.xlsemi.com/datasheet/XL4015-EN.pdf) | 입력 4.5–28 V에 3 A, 입력 8–36 V에 5 A | 위와 같음 |
| [LM7805](https://www.st.com/resource/en/datasheet/l78.pdf), [AMS1117](http://www.advanced-monolithic.com/pdf/ds1117.pdf) | 1.5 A에 입력 최대 35 V, 1 A에 입력 최대 15 V. 남는 전압은 열이 됨 | 위와 같음 |
| [nRF24L01+](https://cdn.sparkfun.com/assets/3/d/8/5/1/nRF24L01P_Product_Specification_1_0.pdf), [BNO055](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bno055-ds000.pdf), EBIMU, [W25Q128](https://www.winbond.com/), [MB85RC256V](https://cdn-learn.adafruit.com/assets/assets/000/043/904/original/MB85RC256V-DS501-00017-3v0-E.pdf), microSD | 화면의 모듈 설명 참고 | 목록과 사양만 표시 |
| RYLR998, XBee 3 PRO | [무선 문서](RADIO_TELEMETRY.md) 참고 | 무선 모의시험 |

국내 비면허 대역은 [917–923.5 MHz](https://www.koreascience.or.kr/article/JAKO201712835102601.pdf)다. E220-900T22S와 E22-900T22S의 기본 주파수는 이 대역 밖이므로 채널을 67–73(917.125–923.125 MHz)으로 바꿔야 한다. 433 MHz 모듈과 SiK는 국내에서 허용되는 주파수와 출력인지 따로 확인한다. 출력과 송신 시간 제한은 현행 기술기준에서 확인한다.

## 지원하는 비행 센서

[비행용 I²C 어댑터](../backend/bench/drivers/FlightSensors.h)는 Arduino `TwoWire`를 사용한다. [빌드 단계](../backend/app/avionics/firmware_sensors.py)에서 `ESP32S3_FLIGHT_SINGLE`의 `sensors.cpp` 사본에 연결하고 원래의 보정·축 변환·필터를 거친다. 아래는 시험에서 선택한 기본 주소다.

| IMU | I²C | 기압계 | I²C |
| --- | --- | --- | --- |
| MPU-9250 | `0x68` | BMP581 | `0x47` |
| MPU-6050 | `0x68` | BMP280 | `0x76` |
| MPU-6500 | `0x68` | BME280 | `0x76` |
| ICM-42688-P | `0x68` | BMP388 | `0x76` |
| LSM6DSOX | `0x6A` | BMP390 | `0x76` |
| LSM6DSO32 | `0x6A` | LPS22HH | `0x5C` |
| BMI088 | 가속도 `0x18`, 자이로 `0x68` | MS5611-01BA03 | `0x77` |

IMU와 기압계는 표의 행과 관계없이 조합할 수 있다. 가속도와 자이로에 서로 다른 IMU 모델을 지정하면 빌드를 사용하는 검증이 중단된다. 모델 ID가 없으면 기존 MPU-9250과 BMP581 경로가 기본이다. SPI 배선과 주소 선택 핀을 읽어 펌웨어 배선을 바꾸지는 않는다.

MPU-9250과 BMP581은 기존 드라이버, MPU-6050은 비행 코드의 6축 경로를 쓴다. MPU-6500은 별도의 6축 경로를 쓴다. BMP280·BME280과 BMP388·390은 [Bosch의 계수 보정식](https://github.com/boschsensortec/BMP3_SensorAPI/blob/master/bmp3.c)과 8개 표본 이동평균을 사용한다. 50 Hz에서 평균으로 인한 지연은 약 70 ms다. MS5611은 PROM의 CRC4를 확인하고 온도·압력 변환을 여러 제어 주기에 걸쳐 처리한다. [독립 레지스터 시험](VIRTUAL_PROTOCOLS_KO.md)과 달리 아래의 비행 시험은 제어기 응답을 다시 궤적 계산에 사용한다.

## 실행 방법

저장소의 `backend` 폴더에서 PowerShell로 실행한다. `uv`, C++17 컴파일러와 로컬 펌웨어 소스가 필요하다. 예제 파일은 데스크톱에서 저장한 `.uarc`로 대체할 수 있다. 결과 폴더는 새 경로를 쓴다.

```powershell
$flight = '../../발사대회/ESP32S3_FLIGHT_SINGLE'
$tag = Get-Date -Format 'yyyyMMdd-HHmmss'
$design = "build/from-circuit-$tag.uarc"
$original = "build/original-$tag"
$candidate = "build/candidate-$tag"
$criteria = '../examples/avionics-criteria.json'

uv run --locked uarc --schematic ../examples/avionics-pinmap.csv --design ../examples/design.json --output $design
uv run --locked uarc --libraries drivers
uv run --locked python scripts/build_avionics_bench.py $flight --offline --virtual-drivers --output $original
uv run --locked python scripts/build_avionics_bench.py $flight --offline --virtual-drivers --candidate --output $candidate
uv run --locked uarc --verify-avionics-offline $design --original $original --candidate $candidate --criteria $criteria --monte-carlo ../examples/monte-carlo.json --realtime --output "build/compare-$tag"
```

회로 인식만 확인할 때는 `--design`과 `--output`을 함께 생략한다. `--sensors`를 넘기면 설계의 센서 구성을 대체한다. 별도의 단축 비행은 `--short-design <파일>`, 이전 기록과의 비교는 기록마다 `--replay <control.csv>`를 추가한다. 검증 종료 코드 2는 기준 미충족이다. `index.html`과 `summary.json`에서 원본과 후보를 구분해 확인한다.

```powershell
uv run --locked python scripts/check_flight_sensors.py $design --bench $candidate --criteria $criteria --output "build/matrix-$tag"
uv run --locked python scripts/export_flight_sensors.py $flight $design --output "build/adapter-$tag"
```

첫 명령은 각 조합에 해당하는 제조사 프리셋으로 기본 비행을 진행한다. 위치와 시드는 유지하되 수정한 노이즈는 각 프리셋의 기본값으로 교체한다. 두 번째 명령은 현재 설계에 맞는 `src/sensors.cpp`, `include/FlightSensors.h`, `sensors.diff`, `selection.json`을 펌웨어 바깥의 새 폴더에 만든다. 이 내보내기는 센서 코드만 포함한다. PC 후보의 착륙 로직과 시험 장치는 포함하지 않는다.

## 착륙과 5 ms 응답 검증

원본 커밋 `995cddd7ff0acc1f74cc411bc277a79dd0653728`과 PC 후보를 비교했다. 기본·단축 비행은 MPU-9250과 BMP581을 사용했다. 아래 시각은 발사 기준이며, 응답은 각 주기의 예정 시작 시각부터 PC가 제어기 응답을 확인할 때까지 측정했다.

| Windows PC 후보 | 지면 접촉 | LANDED | 최종 상태 | 5 ms 초과 / 측정 주기 | 최장 응답 |
| --- | ---: | ---: | --- | ---: | ---: |
| 기본 | 12.410 s | 14.135 s | LANDED | 0 / 3,482 | 2.217 ms |
| 단축 | 6.425 s | 8.175 s | LANDED | 0 / 2,286 | 2.241 ms |
| 비무장 | — | — | SAFE | 0 / 1,899 | 1.162 ms |

- [PC 상태 전환](../backend/app/avionics/candidate.py)은 전개 완료, 연속 하강 추세와 하강 속도를 확인한 뒤 `DESCENT`로 이동한다. [착륙 판정](../backend/bench/offline/pc_guards.h)은 최근 유효한 IMU·기압 표본과 낮은 고도, 안정된 높이·속도·가속도·회전이 1.2초 유지되어야 한다. 지면 접촉 전 `LANDED`는 시험 실패다.
- [PC 비행 루프](../backend/app/avionics/flight.py)는 무장 비행의 실제 계산이 지면 접촉으로 끝난 경우 정지 표본을 3초 더 보낸다. 발사 지점과 같은 고도, 기체 Z축이 위를 향한 자세를 가정한다. 노이즈와 편향을 포함하며 제어기에 접지 시각을 전달하지 않는다. 정지 구간은 비행 중 EKF 오차 계산에서 뺀다. 경사면·튕김·다른 착륙 고도는 미검증이다.
- Windows의 실시간 PC 모드에서는 고정된 5 ms 간격을 유지하고 주기를 건너뛰지 않는다. 파이프 응답을 직접 읽고 타이머 대기를 줄이기 위해 CPU 코어 하나를 집중적으로 사용한다. PC 부하에 따라 지연될 수 있다. 센서 조합 검증은 가상 시간으로 진행하며 각 조합의 실제 5 ms 응답을 보증하지 않는다.

## 통과 범위와 남은 차이

- 후보가 고정 입력·재부팅 37/37, 비행 3/3, 고장 9/9, 몬테카를로 20/20을 통과했다. 별도로 시드 42에서 센서 조합 25/25가 기본 비행과 착륙을 통과했다. 2026-12-29에 센서 4종을 더해 같은 원본에서 만든 후보로 다시 시험했고, 조합 49/49가 기본 비행과 착륙을 통과했다. ESP32-S3용으로는 센서 10종을 다섯 쌍으로 나눠 물리 출력을 끄고 센서 소스를 오브젝트까지 교차 컴파일했다.
- **원본과 후보의 전체 비교는 미통과**다. 원본은 시험 입력과 물리 출력을 함께 허용하는 설정이며 착륙 상태에 도달하지 못했다. 이전 직접 입력 기록과 비교 필드가 모두 같은 재생은 원본 2/4, 후보 0/4였다. 후보의 이전 기록 차이는 참고 항목이다. 새 후보가 기록한 기본·단축·비무장·동시 단절 로그를 동일 빌드에서 재생하면 4/4가 일치했다.
- 두 센서의 동시 단절 시험은 기존 기준에서 비상 명령이 발생해야 통과한다. 원본과 후보 모두 **상승 중 1.600초에 가상 명령을 수락**했다. 이 기준 통과로 실제 동작의 적절성을 판단할 수 없다. 실물 출력, 무선 송신, 보드 실행과 실비행 검증은 수행하지 않았다.
