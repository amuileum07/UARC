# 보드 없이 센서 레지스터와 통신 시험하기

[독립 시험](../backend/scripts/check_virtual_protocols.py)은 PC에서 C++ 장치를 실행한다. 가상 I²C·SPI·UART에서 값과 상태가 어떻게 바뀌는지 검사하고, 통신은 UARC의 실제 [송신 인코더와 수신 디코더](../backend/app/radio/codec.py)로 대조한다. USB 포트를 열거나 전파를 송신하지 않는다.

## 실행

저장소의 `backend` 폴더에서 실행한다. 소스 환경과 C++17을 지원하는 g++가 필요하다. 컴파일러의 실행 경로는 `--cxx`로 지정할 수 있다.

| 확인할 내용 | 명령 |
| --- | --- |
| 외부 드라이버 없이 센서 10종과 UART 4개 방식 확인 | `uv run --locked python scripts/check_virtual_protocols.py` |
| SX1262·SX1276 시험용 배포본 설치 | `uv run --locked uarc --libraries radiolib` |
| SPI 브리지까지 포함한 6개 통신 방식 확인 | `uv run --locked python scripts/check_virtual_protocols.py --radiolib` |
| 실제 MPU9250·Adafruit 드라이버 설치 및 독립 확인 | `uv run --locked uarc --libraries drivers` 실행 후 `uv run --locked python scripts/check_virtual_hardware.py` |

앱에서는 **프로젝트 → 비행 설정 → 가상 하드웨어 · 라이브러리 → RadioLib 설치**를 선택할 수 있다. 설치와 컴파일은 별개다. SPI 시험은 [RadioLib 7.4.0](https://github.com/jgromes/RadioLib/tree/7.4.0)의 [Arduino 배포 ZIP](https://downloads.arduino.cc/libraries/github.com/jgromes/RadioLib-7.4.0.zip)과 [고정한 SHA-256](../backend/app/avionics/libraries.py)을 비교하고 새 임시 폴더에 압축을 푼다. 소스 폴더에서 사용자가 수정한 코드는 자동으로 빌드하지 않는다. 라이브러리 보관 폴더를 바꾼 경우 설치 시 `--libraries --directory build/virtual-libs radiolib`, 검사 시 `--library-dir build/virtual-libs`를 사용한다.

### 비행 기록 재생

[오프라인 펌웨어 검증](AVIONICS_OFFLINE_KO.md)에서 만든 200 Hz `control.csv`를 지정한다. 아래 경로를 자신의 검사 결과에 맞게 바꾼다.

```powershell
$trace = '../build/avionics/200Hz/nominal/control.csv'
uv run --locked python scripts/check_virtual_protocols.py --radiolib --control $trace --output protocols.json
```

`--control`을 생략하면 범위 초과, XBee 이스케이프 문자, 프레임 ID 순환이 포함된 고정 입력을 쓴다. `--output`을 생략하면 표준 출력에 JSON을 표시한다. 기존 파일을 덮어쓰지 않는다. 컴파일 실패, 체크섬 오류를 놓친 경우, 패킷 불일치 등은 종료 코드 1로 보고한다.

- **센서**는 발사 전을 포함한 모든 5 ms 표본을 읽는다. 가속도와 각속도는 비행 어댑터와 같은 축 순서 `(X, Z, −Y)`를 사용한다. 각 장치가 한 주기에 한 번 이상 갱신되도록 시험용 범위와 주기를 설정한다. 실제 장치의 내부 필터와 표본 시각 편차는 계산하지 않는다. 노이즈가 이미 반영된 입력에 노이즈를 다시 더하지 않는다.
- **통신**은 발사 시각 0부터 [각 설정 파일](../examples/radio)의 `period_ms`에 맞춰 기존 32바이트 텔레메트리를 재생한다. 송신 상태, 발신 주소, 수신 데이터와 CRC를 대조한다. 오류 주입은 별도의 고정 시험에서 진행한다.
- **결과**에서 `sensors`는 모델별 표본 수, 범위를 벗어난 축의 누적 개수 또는 최대 기압 복원 오차를 보여 준다. `links`에는 통신 조합별 패킷 수, 확인한 송신 상태 수와 첫 송신·응답·수신 프레임의 16진수 값이 들어 있다. `packets`는 여러 주소와 API 모드로 반복한 횟수까지 더한 값이다. 투명 UART에는 송신 확인 프레임이 없다.

## 센서별 동작

[Wire.h](../backend/bench/virtual/Wire.h)의 `RegisterBank`는 쓰기 허용 비트, 읽으면 해제되는 비트, 1을 쓰면 해제되는 비트와 리셋 기본값을 관리한다. 주소가 없거나 장치가 꺼져 있으면 I²C 주소 NACK, 장치가 명령을 거부하면 데이터 NACK을 돌려준다. [SPI.h](../backend/bench/virtual/SPI.h)는 칩 선택부터 해제까지를 한 전송으로 처리한다. 같은 버스의 주소 충돌과 동시에 활성화한 칩 선택을 검사한다.

| 센서 | 구현 및 시험 범위 |
| --- | --- |
| [MPU-6050](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf) · [MPU-9250](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-9250-Register-Map.pdf) · MPU-6500 | 장치 ID, 절전 및 리셋, 분주기와 범위, 빅엔디언 가속도·온도·각속도, 데이터 준비 해제. MPU-6500은 MPU-9250과 레지스터가 같고 ID가 `0x70`이다. AK8963은 측정 모드와 ST1·ST2, 오버플로를 처리한다. |
| [ICM-42688-P](https://invensense.tdk.com/wp-content/uploads/2020/04/ds-000347_icm-42688-p-datasheet.pdf) | 뱅크 전환과 분리 저장, 뱅크 0의 전원과 측정 설정, 데이터와 인터럽트 상태 |
| [LSM6DSOX](https://www.st.com/resource/en/datasheet/lsm6dsox.pdf) · [LSM6DSO32](https://www.st.com/resource/en/datasheet/lsm6dso32.pdf) | 가속도와 각속도의 독립적인 출력 주기와 감도, 리틀엔디언 데이터, 상태 플래그 |
| [BMI088](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi088-ds001.pdf) | 서로 다른 가속도계·자이로 주소, 전원·범위·주기, 가속도계 SPI 더미 바이트 |
| [BMP581](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp581-ds004.pdf) | 압력 활성화, 대기·강제·주기 측정, 데이터 준비, 24비트 기압·온도 |
| [BMP280](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp280-ds001.pdf) · [BME280](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf) | 장치 ID, 강제·주기 측정, 오버샘플링에 따른 측정 시간, IIR 필터, 리셋. 제조사 보정식 전체와 예시 계수를 쓴다. 기압은 20비트라 복원 오차가 0.2 Pa 이내다. BME280의 습도는 약 41%로 고정한다. |
| [BMP388](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp388-ds001.pdf) · [BMP390](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp390-ds002.pdf) | 각 모델의 ID, 활성화·측정 주기, 데이터 준비, 소프트 리셋. [Bosch 보정식](https://github.com/boschsensortec/BMP3_SensorAPI/blob/master/bmp3.c)에 맞춰 선형으로 환산되는 가상 보정 계수를 사용한다. |
| [LPS22HH](https://www.st.com/resource/en/datasheet/lps22hh.pdf) | 출력 주기, 단일 측정, 24비트 기압과 16비트 온도, 준비·덮어쓰기 상태 |
| [MS5611-01BA03](https://www.te.com/en/product-MS561101BA03-50.html) | I²C와 SPI 명령, PROM 및 CRC4, 기압 D1·온도 D2 변환, 오버샘플링별 대기, ADC 읽기와 리셋. 예시 보정 계수와 1차 보정식을 쓴다. |

비행 펌웨어의 `--offline --virtual-drivers` 빌드는 설계의 센서 프리셋에서 IMU 1개와 기압계 1개를 골라 [가상 I²C](../backend/bench/virtual/FlightRig.h)에 연결한다. [센서 49개 조합과 회로도 적용](FLIGHT_SENSOR_INTEGRATION_KO.md)에서 실행 방법을 확인할 수 있다. [독립 C++ 검사](../backend/bench/virtual/profile_check.cpp)는 같은 기록을 각 장치에 따로 입력해 레지스터 변환을 검사한다.

다음 예는 독립 C++ 코드에서 ICM-42688-P를 연결하고 측정 준비 상태를 읽는 과정이다. PC 전용 빌드에서 `-DUARC_OFFLINE=1`과 `-Ibench/virtual`을 지정한다.

```cpp
#include "SensorProfiles.h"

int main() {
  uarc::Icm42688 imu;
  Wire.attach(0x68, imu);
  Wire.begin();
  Wire.beginTransmission(0x68);
  Wire.write(0x4e);
  Wire.write(0x0f);
  if (Wire.endTransmission()) return 1;
  uarc::Sample sample;
  sample.az = 1.0f;
  uarc::nowUs = 5000;
  imu.update(sample);
  Wire.beginTransmission(0x68);
  Wire.write(0x2d);
  if (Wire.endTransmission(false) || Wire.requestFrom(0x68, 1) != 1) return 2;
  return (Wire.read() & 8) ? 0 : 3;
}
```

## 통신별 동작

| 방식 | PC에서 실행하는 경로와 오류 검사 |
| --- | --- |
| [SX1262](https://github.com/Lora-net/sx126x_driver/blob/master/src/sx126x.c) | SPI 명령, 16비트 레지스터 주소, 버퍼 오프셋, 송수신 상태, IRQ 마스크·해제, DIO1 |
| [SX1276](https://github.com/Lora-net/LoRaMac-node/blob/master/src/radio/sx1276/sx1276Regs-LoRa.h) | 읽기·쓰기 방향, FIFO 포인터와 길이, 송수신 모드, IRQ 플래그·마스크, DIO0 |
| 투명 UART, EBYTE E220·E22·E32, HC-12, SiK | 8N1 송신 입력 속도, 분할 수신, 0x00과 줄바꿈을 포함한 바이트 전달. EBYTE의 모드 핀과 설정 명령은 [스케치 시험](MCU_FIRMWARE_KO.md#gps와-무선-모듈-연결)에서만 다룬다. |
| [RYLR998](https://reyax.com/upload/products_download/download_file/LoRa_AT_Command_RYLR998_RYLR498_EN.pdf) | `AT`, 주소 조회·설정, `AT+SEND`, `+OK`, `+RCV`, 길이 오류, 수신 버퍼 부족, 다른 목적지 |
| [XBee 3 PRO IEEE 802.15.4](https://docs.digi.com/resources/documentation/digidocs/90002273/reference/r_frame_0x10.htm) | AP=1·2, 16비트 주소의 0x01→0x89·0x81, 64비트 주소의 0x10→0x8B·0x90, 기존 0x00→0x89·0x80 형식 수용 |
| [XBee 3 PRO Zigbee](https://docs.digi.com/resources/documentation/digidocs/90001539/reference/r_frame_0x8b.htm) | AP=1·2, 64비트 주소의 0x10→0x8B·0x90, IEEE 전용 프레임 거부 |

[브리지 시험](../backend/bench/virtual/bridge_check.cpp)은 송신기와 수신기를 별도로 두고 양쪽에서 같은 [브리지 소스](../backend/bench/lora_bridge/src/main.cpp)를 실행한다. RadioLib의 SPI 전송을 [가상 칩](../backend/bench/virtual/LoRaDevices.h)에 전달한다. 송신 완료 신호가 사라졌을 때의 시간 초과, 잘못된 텔레메트리 거부, 수신 CRC 오류 후 다음 정상 프레임의 복구도 검사한다.

[UART 모뎀](../backend/bench/virtual/Modems.h)은 가상 시간에 따라 송신 버퍼에서 문자를 꺼낸다. 응답은 완성된 프레임 단위로 큐에 넣는다. XBee는 길이와 체크섬, 이스케이프, ID 0의 상태 응답 생략, 주소 불일치와 링크 단절을 처리한다. 로컬 AT 조회는 AP와 MY를 지원한다. [검사 코드](../backend/bench/virtual/uart_check.cpp)에서 분할 입력과 오류 복구를 재현할 수 있다.

## 결과 해석

검사 성공은 구현한 레지스터와 프레임의 관찰값이 예상과 일치했다는 뜻이다. 미구현 레지스터는 일반 저장 공간으로 남을 수 있으며 일부 설정 명령은 효과 없이 수락된다. 모든 센서 FIFO, 필터, 부팅 시간, 전기적 타이밍은 재현하지 않는다. 특히 MS5611 이외의 장치는 측정을 켠 뒤 첫 표본부터 값을 제공한다.

무선 시험은 텔레메트리 단방향이다. RF 전파, 안테나, 주파수 일치, 실제 전송 시간, Zigbee 가입·경로 설정은 모델링하지 않는다. RSSI·SNR은 시험용 값이다. 기존 [링크 시뮬레이션](RADIO_TELEMETRY.md)은 손실과 지연을 계산한다. 실제 제어 주기, 착륙 상태와 보드 검증 결과는 [펌웨어 비교 보고서](AVIONICS_OFFLINE_KO.md)에서 별도로 판정한다.

## 착륙 판정 추가 후 검증

새 기본 비행에서 접지 후 정지 구간을 포함한 3,482개 표본을 센서 10종에 각각 재생했다. 6가지 통신 방식의 10개 구성에서 1,148개 패킷이 일치했다. SX1262·SX1276이 156개, 투명 UART·RYLR998이 62개, XBee 3 PRO IEEE 802.15.4와 Zigbee가 각각 620개와 310개다. [PC 수정 후보의 비행 결과](FLIGHT_SENSOR_INTEGRATION_KO.md)는 별도로 판정한다.

## 착륙 판정 추가 전 검증 예시

펌웨어 커밋 `995cddd7ff0acc1f74cc411bc277a79dd0653728`에서 만든 PC 수정 후보의 기본 비행 기록을 재생했다. 센서 10종이 각각 2,882개 표본을 읽었다. 관성센서 범위 초과는 없었고 기압의 최대 복원 오차는 0.012 Pa 미만이었다. 이 오차는 가상 입력을 레지스터로 변환하고 다시 복원했을 때의 차이다.

| 통신 방식 | 조합 | 수신 일치 | 송신 상태 일치 |
| --- | ---: | ---: | ---: |
| SX1262 · SX1276 | 2 | 126/126 | 126/126 |
| 투명 UART | 1 | 25/25 | 해당 없음 |
| RYLR998 | 1 | 25/25 | 25/25 |
| XBee 3 PRO IEEE 802.15.4 | 4 | 500/500 | 500/500 |
| XBee 3 PRO Zigbee | 2 | 250/250 | 250/250 |
| 합계 | 10 | 926/926 | 901/901 |

별도로 진행한 **펌웨어 비교 146건은 종합 미통과**였다. 고정 입력·재부팅 시험은 원본 20/37, PC 수정 후보 37/37이었다. 후보는 기본·단축 비행에서 착륙 상태로 전환하지 못했고 기본·단축·비무장 순으로 PC의 5 ms 기한을 4·5·17회 넘겼다. 기존 직접 입력 기록 4건과의 전체 필드 일치는 원본 2건, 후보 0건이었다. PC 응답 시간은 실행 당시 부하에 따라 달라진다.
