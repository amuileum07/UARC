# UNIST-AERO ROCKET SIMULATOR

[English](./README.md) · **한국어**

[![PyPI 버전](https://img.shields.io/pypi/v/uarc-simulator)](https://pypi.org/project/uarc-simulator/)
[![MIT 라이선스](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

**UARC**는 UNIST 학부 로켓 동아리 AERO를 위한 데스크톱 로켓 시뮬레이터입니다.
기체를 설계하고 발사장의 지형과 기상을 적용한 뒤, RocketPy 기반 6자유도 비행 계산으로
이륙부터 착륙까지의 궤적을 확인할 수 있습니다. 설계도, 3D 모델, 지도, 결과 그래프는
원하는 위치에 배치할 수 있습니다.

[설치 및 실행](#설치-및-실행) · [첫 비행](#첫-비행) · [공력 모델 선택](#공력-모델-선택) · [시뮬레이션 평가](./docs/SIMULATION_ASSESSMENT_KO.md)

![기체를 3D로 돌려 보고 화약 사출과 연결줄을 넣은 2단 로켓으로 나눈 다음 UNIST 발사장에서 시뮬레이션을 실행하고, 줄 장력과 비행 이벤트를 보며 비행을 재생한 뒤 분리 결과와 단별 착륙 분포를 확인하는 모습](./.github/media/uarc-demo-ko.webp)

_UARC 0.12.2에서 기본 예제 기체와 무풍 표준대기를 사용했습니다. 최고점에서 화약으로 두 단을 분리하고, 줄로 이어진 채 낙하산 하나로 함께 내려옵니다. 착륙 분포는 조건을 바꿔 60회 반복 계산한 결과이며, 계산을 기다리는 시간은 잘라냈습니다. 비행은 2배속으로 재생했습니다._

## 주요 기능

### 기체 설계와 CAD

- 동체, 노즈콘, 핀, 모터, 탱크, 회수 장치의 치수와 재질을 편집합니다. 질량, 무게중심(CG), 관성 모멘트를 계산하고 실측값으로 보정할 수 있습니다.
- 2~4단 로켓을 설계합니다. 분리 조건, 화약 사출과 전단핀, 상단 점화, 단 사이를 잇는 연결줄을 정하고 단별 비행과 착륙 분포, 줄에 걸리는 장력을 확인합니다.
- 같은 설계를 SVG 2D 도면과 Three.js 3D 모델로 확인합니다. `.uarc` 파일을 저장하고 다시 열거나, [OpenRocket의 1단 로켓 설계](./docs/OPENROCKET.md)를 가져옵니다.
- [전체 로켓 STEP](./docs/STEP_ROCKET_KO.md)을 동체, 노즈콘, 핀 등 편집 가능한 부품으로 변환합니다. 사각 평판(`square`), 대칭 이중 쐐기(`double_wedge`), 육각 베벨(`hexagonal`) 핀 단면을 자동으로 구분합니다.
- [STL 부품과 강체 STEP 조립체](./docs/DESIGN_INPUTS_KO.md)를 배치하고 회전하면 해당 부품의 질량과 관성을 비행 계산에 반영합니다.

### 발사 환경과 비행 분석

- 한글·영문 지명 검색, 지도 클릭 또는 좌표 입력으로 발사장을 정합니다. Open-Meteo의 NOAA GFS·ECMWF IFS 예보, 와이오밍대 고층기상 관측 자료, CSV·Excel(`.xlsx`) 파일을 사용할 수 있습니다.
- AWS 공개 수치표고모델(DEM), 로컬 GeoTIFF·IMG 파일 또는 OpenTopography에서 지형을 불러옵니다. 적용한 지형과 궤적이 처음 만나는 지점을 계산하고 Cesium 지도에 비행 경로와 예상 착륙 지점을 표시합니다.
- [기체 형상에 따른 항력](./docs/AERODYNAMICS.md)을 추정하거나, Gmsh와 SU2로 기체 전체의 압력 항력을 계산합니다. 부품 장착 전후의 CFD 결과로 [추가 항력](./docs/DESIGN_INPUTS_KO.md)을 입력할 수도 있습니다.
- 실행 이력과 그래프를 확인하고 비행 데이터를 CSV로 내보냅니다. [몬테카를로 분석](./docs/FLIGHT_ANALYSIS.md#monte-carlo-trials)으로 질량, 추력, 항력, 바람 등의 차이가 결과에 미치는 영향을 살펴봅니다. 배터리, 전선, 납땜 저항으로 [낙하산 점화 전류의 여유](./docs/FLIGHT_ANALYSIS.md#parachute-ignition-circuit)도 계산합니다. 시드를 저장하면 같은 조건을 재현할 수 있습니다.
- [비행 기록과 비교](./docs/FLIGHT_ANALYSIS.md#comparing-with-a-flight-record)에서 실제 기압고도계 CSV를 불러오면 상승 곡선에 맞는 항력·추력 배율을 추정합니다. 결과를 검토한 뒤 다음 설계에 적용할 수 있습니다.

### 에비오닉스와 원격 측정

- 기압계, 가속도계, 자이로스코프의 모의 측정값을 기록합니다. [제조사 자료에 따른 프리셋 14종](./docs/FLIGHT_ANALYSIS.md#manufacturer-presets)을 선택하거나 잡음과 편향을 직접 입력합니다.
- [회로도나 핀 맵](./docs/FLIGHT_SENSOR_INTEGRATION_KO.md)으로 센서와 오프라인 무선 프로필을 선택합니다. [예제 핀 맵](./examples/avionics-pinmap.csv)으로 시작할 수 있습니다.
- [MCU 펌웨어 시험](./docs/MCU_FIRMWARE_KO.md): Teensy, ESP32, RP2040 보드마다 코드 폴더를 지정하면 현재 로켓의 비행에서 낙하산을 언제 펴는지 PC에서 확인합니다. 낙하산 2개, 비행 중 재부팅과 신호 끊김, ESP32의 FreeRTOS·WiFi·웹 서버·블루투스를 지원합니다. u-blox GPS 4종, XBee(802.15.4·Zigbee)·EBYTE LoRa·RYLR998·HC-12·SiK와 SPI 방식 SX1276·SX1262·nRF24L01+ 무선 모듈, SPI·I²C 센서, EBIMU 자세 센서, FRAM, SPI 플래시와 배터리 전압, 웹페이지나 블루투스에 접속하는 휴대폰도 가상으로 연결할 수 있습니다. [지상국](./docs/MCU_FIRMWARE_KO.md#지상국)의 위치, 회로, 코드와 MAC 같은 무선 주소를 넣으면 로켓과 통신이 되는지도 확인합니다. C++ 컴파일러가 필요합니다.
- 동아리의 [ESP32-S3 비행 제어 코드](./docs/AVIONICS_BENCH.md)를 PC에서 200 Hz로 실행합니다. [고장·재부팅·회수 명령 비교](./docs/AVIONICS_OFFLINE_KO.md), [P0 재검증](./docs/AVIONICS_P0_KO.md), [착륙·응답 시간 시험](./docs/FLIGHT_SENSOR_INTEGRATION_KO.md) 결과를 확인할 수 있습니다.
- [라이브러리 관리자](./docs/VIRTUAL_HARDWARE_KO.md)로 Arduino, GitHub, ZIP 패키지를 가져옵니다. 가상 I²C로 IMU와 기압계 조합 49가지를 시험하고 [레지스터·무선 모델](./docs/VIRTUAL_PROTOCOLS_KO.md)에서 제어 기록을 재생합니다.
- ESP32-S3, Teensy 4.1·4.0, Raspberry Pi Pico(RP2040)용 [격리된 USB 시험 환경](./docs/AVIONICS_BENCH.md#isolated-usb-boards)을 빌드할 수 있습니다. [LoRa·XBee 3 PRO 원격 측정](./docs/RADIO_TELEMETRY.md)은 오프라인 재생, 직렬 하향 전송, 지상 수신 기록을 지원합니다.

## 설치 및 실행

### 데스크톱 배포판

[GitHub Releases](https://github.com/amuileum07/UARC/releases)에서 운영체제에 맞는 압축 파일을 받습니다.
압축을 풀 때 **`_internal/`을 포함한 `UARC/` 폴더 전체**를 유지하세요. Python과 기본 의존성이 포함되어 있습니다.

| 운영체제 | 실행 파일 | 실행 환경 |
| --- | --- | --- |
| Windows x64 | `UARC/UARC.exe` | .NET Framework 4.6.2 이상과 WebView2 107 이상을 확인하고, 누락 시 동의를 받아 설치합니다. |
| Linux x64 | `./UARC/UARC` | Ubuntu 22.04 이상과 호환되는 그래픽 데스크톱 환경이 필요합니다. |
| macOS Apple Silicon | `./UARC/UARC` | 시스템 WebKit을 사용합니다. macOS 15에서 빌드·점검하며 Intel Mac은 지원하지 않습니다. |

처음에는 [변환된 예제 설계](./examples/rocket.uarc)를 열어 보세요. STEP을 새로 변환할 때는 Open CASCADE가,
새 CFD 해석에는 Gmsh와 SU2가 필요하며, 없으면 처음 쓸 때 앱이 자동으로 내려받아 설치합니다. 변환이나 해석을 마친 `.uarc` 파일은 이 도구들 없이도 실행할 수 있습니다.
[STEP 변환과 자동 설치 안내](./docs/STEP_ROCKET_KO.md)을 참고하세요.

### Python 패키지

[PyPI 패키지](https://pypi.org/project/uarc-simulator/) 이름은 **`uarc-simulator`**, 실행 명령은 **`uarc`**입니다.
PyPI의 `uarc`는 다른 프로젝트입니다. 상단 버전 배지는 PyPI에 공개된 최신 버전을 표시합니다.
현재 **Python 3.13.x**를 지원하며, 빌드한 화면과 예제가 포함되어 있습니다. Node.js와 pnpm은 소스 개발에만 필요합니다.

[uv](https://docs.astral.sh/uv/getting-started/installation/)가 있으면 다음 한 줄로 실행할 수 있습니다.

```bash
uvx --python 3.13 --from uarc-simulator uarc
```

계속 사용하려면 아래 방법 중 하나를 선택하세요.

| 도구 | 설치 | 실행 | 업데이트 |
| --- | --- | --- | --- |
| uv | `uv tool install --python 3.13 uarc-simulator` | `uarc` | `uv tool upgrade uarc-simulator` |
| [pipx](https://pipx.pypa.io/latest/how-to/install-pipx.html) | `pipx install --python 3.13 uarc-simulator` | `uarc` | `pipx upgrade uarc-simulator` |
| 가상환경의 pip | `python -m pip install uarc-simulator` | `uarc` | `python -m pip install --upgrade uarc-simulator` |
| uvx | 실행 시 격리된 환경을 만듭니다. | 위의 `uvx` 명령 | `uvx` 뒤에 `--refresh` 추가 |

설치 후 명령을 찾지 못하면 `uv tool update-shell` 또는 `pipx ensurepath`를 실행하고 터미널을 다시 엽니다.
pip를 쓸 때는 먼저 Python 3.13 가상환경을 만들고 활성화합니다.

| 환경 | 생성 | 활성화 |
| --- | --- | --- |
| Windows PowerShell | `py -3.13 -m venv .venv` | `.\.venv\Scripts\Activate.ps1` |
| Linux·macOS | `python3.13 -m venv .venv` | `source .venv/bin/activate` |

Windows에서는 초기 설정 창을 위해 Tcl/Tk가 포함된 Python이 필요합니다.
Linux에서는 PySide6와 Qt가 함께 설치되며 시스템 그래픽 라이브러리가 필요합니다.
Apple Silicon에서는 rasterio 패키지 때문에 macOS 14 이상이 필요합니다.
[플랫폼별 설치 안내](./docs/PACKAGING.md)와 [Linux·Conda 그래픽 문제 해결](./backend/README.md#linux--conda-graphics-runtime)도 참고하세요.

## 첫 비행

화면의 기본 언어는 한국어입니다. 상단 탐색 막대 오른쪽에서 언어를 바꾸면 다음 실행에도 유지됩니다.

1. 앱은 부품이 없는 **새 설계**로 시작합니다. 왼쪽 **프로젝트**의 **부품 추가**에서 노즈와 동체를 더하고 **모터 · 추진제**에서 모터를 고르거나, **예제 로켓 열기**로 완성된 기체를 불러옵니다. 예제의 부품과 모터 수치, 새 설계의 항력계수 0.5는 가상으로 설정한 값입니다. 실제 기체를 검토할 때는 질량, 치수, 핀 단면, 추력 곡선을 먼저 맞춥니다.
2. **발사장**에서 위치를 선택하고 지형을 불러옵니다. 새 프로젝트는 UNIST에서 시작하며, 지형 표고에 발사대 높이를 더해 발사 고도를 정합니다.
3. 발사 시각과 시간대를 설정하고 기상 자료를 미리 본 뒤 적용합니다.
4. 기체 미리보기 아래에서 **안정 여유**를 확인합니다. 값이 음수이거나 1 cal 미만이면 경고가 뜹니다. 경고가 있어도 실행할 수 있습니다.
5. **F5**로 실행하고 **분석**에서 결과를 선택해 그래프와 지도 궤적을 확인합니다. **Ctrl+S**로 설계를 저장합니다.

### 비행 재생

- **비행 결과**에서 0.25배부터 30배까지 재생 속도를 고릅니다. 그래프를 누르거나 드래그하면 시계, 계기판, 지도와 수치 표가 같은 시각으로 이동합니다. **Max Q**를 누르면 동압이 가장 높았던 시각으로, **최고점**을 누르면 최고 고도에 도달한 시각으로 이동합니다.
- **전체 궤적**으로 비행을 한눈에 보고 **측면**과 **상공**에서 높이와 수평 이동을 확인합니다. **기체 추적**은 로켓을 화면 가운데에 두고, **기체 시점**은 기수 방향을 보여 줍니다. 지도에서 비행 단계 이름을 누르면 해당 단계가 시작되는 시각으로 이동합니다.
- **발사점 기준 고도**는 발사 고도에서 얼마나 올라갔는지, **지표면까지**는 바로 아래 지형과의 높이 차이를 나타냅니다. 평지 모드에서는 발사 고도의 기준 평면을 사용합니다. **비교점 지정**을 누른 뒤 시간을 옮기면 경과 시간과 선택한 변수의 변화량이 표시됩니다. **전 구간**으로 확대와 조회 제한을 해제합니다.

지도에서는 기체와 낙하산을 실제보다 크게 보여 줍니다. 6자유도 비행의 기체 자세는 저장된 회전값을 사용하며, 낙하산 전개 뒤에는 마지막 계산 자세를 유지합니다. 낙하산 그림은 전개 상태를 나타냅니다. 3자유도 비행은 위치를 점으로 표시합니다. 예전 기록에 없는 계기값은 **동일 입력 재실행**으로 새로 기록할 수 있습니다.

온라인 자료를 처음 받을 때는 인터넷 연결이 필요합니다. 저장한 설계와 실행 기록에는
적용한 기상·지형 자료와 입력 파일이 남아 오프라인에서도 같은 조건으로 다시 계산할 수 있습니다.
자세한 조작법은 [작업 공간 안내](./frontend/README.md)에 있습니다.

터미널에서도 실행할 수 있습니다. 아래 예시에서 `my-rocket.uarc`를 저장한 파일 경로로 바꾸세요.

```bash
uarc --help
uarc --simulate my-rocket.uarc --design
uarc-data --help
```

## 공력 모델 선택

**로켓 전체 · 항력 · 실측값 → 기체 항력 → 항력 계산 방식**에서 형상 기반 모델이나 직접 입력을 선택합니다.
기본 예제는 가상의 고정 항력계수를 사용합니다. 기체 형상이 지원 범위에 맞고 최고 속도가 마하 1.2 이하라면
**형상 기반 Cd₀ · Mach 0–1.2 (권장)**을 먼저 사용하세요.
SU2 해석은 **프로젝트 → 파일에서 가져오기 → 전체 로켓 STEP 가져오기 → SU2 · 전체 기체 CFD 해석**에서 시작합니다.

| 모델 | 계산 범위 | 적용 조건과 용도 |
| --- | --- | --- |
| `transonic_v1` | 마하 0–1.2 | 원뿔, 오자이브, 포물선, Haack 계열 노즈를 지원합니다. 아음속 항력에 노즈·핀·보트테일의 파동 항력과 기저 항력 증가를 더합니다. |
| `subsonic_v2` | 마하 0–0.7 | 핀 가장자리, 핀과 동체의 간섭, 발사 안내 부품을 반영합니다. 타원형 노즈 등 천음속 모델이 지원하지 않는 형상에 쓸 수 있습니다. |
| `subsonic_v1` | 마하 0–0.7 | 뾰족한 노즈, 원통형 동체, 얇은 유선형 핀을 가정하는 기존 모델입니다. |
| `compressible_v1` | 마하 0–3 | 길이가 지름의 3–10배인 원뿔형 노즈와 지름이 일정한 원통형 동체에 적용합니다. 사다리꼴 핀 3개 또는 4개를 이중 쐐기 단면으로 근사합니다. 두께는 시위의 5% 이하, 중간 시위선 후퇴각은 ±10° 이내여야 합니다. |
| `su2_rans_sa_v1` | 마하 0.05–3에서 해석 지점 선택 | [전체 기체 STEP](./examples/rocket.step)에서 얻은 외형에 등간격 방사형 핀 3–16개가 한 세트로 있어야 합니다. 3차원 압력 항력에 비행 중 레이놀즈수와 표면 거칠기에 따른 난류 마찰 항력을 더합니다. |
| `su2_rans_body_v1` | SU2와 같은 범위 | [축대칭 동체·기저부의 벽면 격자](./docs/SU2_BODY_VALIDATION_KO.md)에 SA 또는 SST 난류 모델을 쓰고 3차원 핀 압력 항력을 결합합니다. 핀이 동체 후류에 미치는 영향은 빠집니다. |
| 수동 입력 | 입력한 자료에 따름 | 연소 중과 연소 후의 실측 항력 곡선이나 별도 해석 자료가 있을 때 사용합니다. |

자동 모델의 마하수 상한을 넘으면 계산이 중단됩니다. SU2에서는 **실제로 해석한 마지막 마하수**가 상한입니다.
예를 들어 마하 0.5까지만 해석한 표로는 마하 0.8에 도달하는 비행을 끝까지 계산할 수 없습니다.

형상 기반 모델과 SU2 표의 기준은 받음각 0°의 항력계수(`Cd0`)입니다. 비행 중에는 상대풍을 이용해
[받음각에 따른 축방향 항력 보정](./docs/AERODYNAMICS.md#angle-of-attack-in-flight)을 적용합니다.
보정 배율은 17°에서 최대 1.30입니다. 수동 곡선의 경우 `auto`에서는 원래의 입력을 유지합니다.

## 예측 결과를 해석하는 법

UARC는 **1단 로켓의 예비 설계와 비행 조건 비교**에 적합합니다.
[v0.7.1 시뮬레이션 평가](./docs/SIMULATION_ASSESSMENT_KO.md)에서 실측 비교, 수치 계산 점검, 남은 검증 과제를 확인할 수 있습니다.

| 항목 | 확인된 결과 | 해석할 때 주의할 점 |
| --- | --- | --- |
| 최고 고도 | [학생 로켓 11대](./docs/VALIDATION.md#published-student-rocket-flights-2026-12-29)의 기압고도계 기준 평균 절대백분율 오차는 **7.5%**입니다. 7대가 실측값의 ±10% 안에 들었습니다. | `transonic_v1`으로 계산한 최고 마하수는 0.25–1.01입니다. 개별 오차는 −16.6%에서 +14.7%까지 분포했습니다. |
| 몬테카를로 분석 | 권장 입력으로 기체당 60회 계산했을 때 11건 중 10건에서 실측값을 환산한 높이가 5–95백분위 구간에 들었습니다. | 입력 표준편차는 이 비행들의 오차를 확인한 뒤에 정했습니다. 다른 비행의 포함 확률을 보장하지 않습니다. |
| 최고점 도달 시간과 착륙 | 비행에 따라 최고점에 최대 3.1초 일찍 도달하거나 0.7초 늦게 도달한다고 예측했습니다. [회수 검증](./docs/RECOVERY_VALIDATION_KO.md)은 착륙 추정 2건과 하강 중 기록이 끝난 2건을 분리합니다. | 예측 시각만으로 낙하산 전개를 결정하거나 예상 착륙 지점만으로 안전 구역을 정하지 마세요. |
| SU2 항력 | [고속 비교 기록](./docs/validation/su2_highspeed_audit.json)에서 85개 계산이 수렴했습니다. 마하 1.06–2.91에서 계산한 항력계수는 NACA RM A53D02 모형의 측정값보다 1.6–15.1% 낮았습니다. | [다른 두 원통형 기체](./docs/AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01)의 마하 0.9 항력은 각각 32%, 59% 높게 나왔습니다. 기체와 속도에 따라 오차 방향도 달라집니다. |

기압고도계 로그와 비교할 때는 **고도계 표시 최고 고도**(`apogee_barometric_agl_m`)를 사용하세요.
표준대기를 가정하는 고도계의 표시값은 발사점 기준 실제 높이(`apogee_agl_m`)와 다를 수 있습니다.

<details>
<summary>공력 모델별 비교 결과 더 보기</summary>

- [아음속 항력](./docs/AERODYNAMICS.md#comparison-with-flights) — Estes Alpha 계열 4종의 비행 기록에서 역산한 항력계수와 비교하면 `subsonic_v1`의 오차는 −51%에서 −4%, `subsonic_v2`는 −14%에서 +23%였습니다. [OpenRocket과의 비교](./docs/AERODYNAMICS.md#external-subsonic-benchmark)는 두 계산 모델 사이의 차이를 보여 줍니다.
- [압축성 모델의 개별 항](./docs/AERODYNAMICS.md#nasanaca-verification-audit) — 원뿔 표면 압력은 NASA SP-3004 기준표와 0.055% 이내, 2차원 이중 쐐기의 압력 항력은 NACA TN 1371과 0.68% 이내로 일치했습니다. 이 수치는 기체 전체의 항력 오차를 뜻하지 않습니다.
- [SU2의 기저부 해석](./docs/SU2_BODY_VALIDATION_KO.md) — 마하 0.9·1.05·1.2의 빠른 확인 격자에서 축대칭 SST와 3차원 핀 SA를 조합하면 전체 항력계수의 평균 절대백분율 오차가 원통형 후단에서 42.8%에서 21.4%로, 보트테일이 있는 형상에서 43.5%에서 19.8%로 줄었습니다. 짧고 가파른 보트테일의 두 조건에서는 오차가 커졌습니다.

</details>

### 검증이 더 필요한 영역

- **추진 중의 기저 항력** — SU2는 연소 중과 연소 후 모두 닫힌 기저면을 가정합니다. 배기 제트와 후류의 상호작용은 계산하지 않습니다.
- **핀과 동체 형상** — 예제 기체의 SU2 계산에서 이중 쐐기 핀을 사각 평판으로 바꾸면 전체 항력이 마하 2에서 42%, 마하 2.5에서 48% 증가했습니다. 실제 가공 단면을 확인하세요. 보트테일의 항력 감소량도 형상에 따라 과대평가할 수 있습니다. 카메라 덮개, 핀 브래킷, 전개한 에어브레이크 등은 별도의 항력 자료가 필요합니다.
- **받음각과 안정성** — 안정 여유는 마하 0.3의 작은 받음각을 기준으로 계산합니다. 큰 받음각, 역류, 유동 박리, 공력 가열, 기체 변형이 있는 비행은 검증 범위를 벗어납니다.
- **경계층과 격자** — 표면 마찰 계산은 처음부터 난류를 가정합니다. 작은 층류 모형이나 마하 2 이상에서 Haack 계열 노즈 끝의 충격파를 충분히 분해하지 못하는 격자에서는 오차가 커질 수 있습니다.
- **지형과 기상** — 지형 해상도와 표고 기준을 확인하세요. AWS 지형에서 바다는 해수면(0 m)으로 계산합니다. 발사점이 해수면보다 낮으면 간척지나 분지로 보고 원래 표고를 유지합니다. 발사점은 해수면보다 높고 주변에 그보다 낮은 육지가 있으면 로컬 DEM을 사용하세요. 지형을 적용한 비행에서는 기상 자료의 최저 고도보다 [최대 100 m 아래](./docs/VALIDATION.md#landing-below-the-weather-data-2026-12-29)까지 기압을 추정하고 기온·바람은 최저층 값을 유지합니다. 그보다 더 내려가거나 자료 상단을 넘으면 계산이 중단됩니다.

## 개발 계획

1. **공력 검증** — 받음각별 하중과 연소 중·후 기저 압력을 실측과 비교합니다. 동체와 핀의 후류를 같은 3차원 벽면 격자로 해석하고 노즈 끝 충격파, 곡면 핀, 에어브레이크 전개각에 따른 추가 항력을 검증합니다.
2. **하드웨어 시험** — 실제 보드에서 센서 지연과 200 Hz 제어 주기를 측정합니다. 센서 동시 단절 시 동작과 원본 펌웨어의 시험 입력·물리 출력 분리도 점검합니다.
3. **실비행 비교** — 동아리 기체의 반복 비행으로 보정 효과와 낙하산 하강·착륙 오차를 평가하고, 실측 입력 사이의 상관관계를 확인합니다.
4. **CAD 조립체** — 곡면 트랜지션, 지름 단차, 캠버나 한쪽 베벨이 있는 핀의 인식 범위를 넓히고 연소 중 중심축에서 벗어난 추진제의 영향을 반영합니다.

## 문서와 개발 참여

| 주제 | 관련 문서 |
| --- | --- |
| 기여 절차와 코드 작성 규칙 | [기여 안내](./CONTRIBUTING.md) · [코딩 스타일](./CODING_STYLE.md) |
| 구조, 데이터 흐름, 소스 설치와 테스트 | [아키텍처](./docs/ARCHITECTURE.md) · [개발 환경](./docs/DEVELOPMENT.md) |
| 화면 조작, 지도, 기상, Python 명령과 저장소 | [프런트엔드](./frontend/README.md) · [백엔드](./backend/README.md) |
| 부품 좌표, 질량, 재료와 조립 | [설계 기준](./docs/DESIGN.md) · [설계 입력](./docs/DESIGN_INPUTS_KO.md) |
| 설계 파일 가져오기 | [OpenRocket](./docs/OPENROCKET.md) · [전체 로켓 STEP과 SU2](./docs/STEP_ROCKET_KO.md) |
| 공력 방정식과 실험 비교 | [공력 모델](./docs/AERODYNAMICS.md) · [SU2 벽면 격자 검증](./docs/SU2_BODY_VALIDATION_KO.md) |
| 비행 로그, 센서, 예측 오차 | [비행 분석](./docs/FLIGHT_ANALYSIS.md) · [검증 기록](./docs/VALIDATION.md) · [시뮬레이션 평가](./docs/SIMULATION_ASSESSMENT_KO.md) |
| 실행 파일·PyPI 빌드, CI와 릴리스 | [패키징](./docs/PACKAGING.md) · [CI 및 릴리스 안내](./docs/CI_RELEASE_GUIDE.md) |

관리자는 **Actions → Release UARC → Run workflow**에서 [배포 절차](./docs/PACKAGING.md#manual-github-actions-releases)를 시작합니다.
기본값은 패치 버전 증가이며 마이너·메이저 버전 증가나 직접 지정도 가능합니다.
기본으로 켜진 `desktop_acceptance`는 배포 전 최종 압축 파일에서 화면, 3D 표시, 종료 후 재실행을 확인합니다.

재현할 수 있는 문제는 [GitHub Issues](https://github.com/amuileum07/UARC/issues)에 알려 주세요.

## 기여자

[![UARC 기여자](https://contrib.rocks/image?repo=amuileum07/UARC)](https://github.com/amuileum07/UARC/graphs/contributors)

## 라이선스

UARC는 [MIT 라이선스](./LICENSE)로 배포합니다. 함께 배포하는 외부 소프트웨어의 고지 사항은 [Licenses](./Licenses/)에 있습니다.
