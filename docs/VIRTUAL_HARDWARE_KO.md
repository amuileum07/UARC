# 가상 하드웨어와 외부 라이브러리

**프로젝트 → 비행 설정 → 가상 하드웨어 · 라이브러리**에서 설치한다. PC 벤치의 센서 드라이버를 준비하려면 **드라이버 4종 설치**를 선택한다. 설치 목록에서 각 버전의 출처, SHA-256과 소스 폴더를 확인할 수 있다. 이 설정은 PC의 UARC 데이터 폴더에 저장된다. 설계 파일을 열거나 일반 비행 계산을 실행해도 라이브러리가 자동으로 설치되거나 실행되지 않는다.

**통신 검증용 드라이버 → RadioLib 설치**는 SX1262·SX1276 SPI 브리지 시험에 필요한 7.4.0을 따로 받는다. [레지스터와 통신 시험](VIRTUAL_PROTOCOLS_KO.md)에서 센서 10종, LoRa·XBee 3 PRO 6개 방식의 실행법과 구현한 동작을 확인할 수 있다.

## 설치 방법

| 가져올 위치 | 입력과 동작 |
| --- | --- |
| Arduino | 이름 일부로 검색해 설치한다. 버전을 고정하려면 `MPU9250@0.4.8`처럼 입력한다. 이름만 입력하면 이름별 최신 버전을 최대 30개 표시한다. [Arduino 공식 목록](https://downloads.arduino.cc/libraries/library_index.json.gz)의 SHA-256과 ZIP 내부 이름·버전을 대조한다. |
| GitHub | 공개 저장소의 `소유자/저장소` 또는 HTTPS 주소와 태그·브랜치·커밋을 입력한다. 선택적으로 ZIP의 SHA-256을 지정할 수 있다. 같은 빌드를 재현할 때는 커밋과 해시를 기록한다. |
| ZIP | 운영체제의 파일 선택창에서 라이브러리 하나를 담은 파일을 선택한다. ZIP 루트나 단일 최상위 폴더에 이름과 버전이 있는 [library.properties](https://docs.arduino.cc/arduino-cli/library-specification/) 또는 `library.json`이 필요하다. |

개별 라이브러리의 추가 의존성은 각각 설치한다. **드라이버 4종 설치**에는 필요한 의존성이 포함돼 있다. 한 파일 최대 32 MiB, 압축 해제 후 96 MiB, 항목 5,000개까지 지원한다. 경로 이탈, 심볼릭 링크, 중복 파일명, 암호화된 항목은 거부한다. 설치 도중 패키지의 스크립트를 실행하지 않는다. 해시는 파일의 일치 여부를 확인하며 코드의 동작까지 검증해 주지는 않는다.

기본 보관 위치는 Windows에서 `%LOCALAPPDATA%\uarc\libraries`다. 앱을 `--data-dir <경로>`로 실행했다면 해당 경로의 `libraries`를 사용한다. `packages/<SHA-256>/` 안에 원본 `archive.zip`, 설치 정보 `release.json`, 압축을 푼 `source/`가 있다. 다른 프로젝트에 사용하려면 설치 목록의 소스 폴더를 해당 프로젝트의 라이브러리 경로로 지정한다. Arduino IDE와 PlatformIO의 전역 설치 폴더는 변경하지 않는다.

### 명령줄

아래 PowerShell 예시는 저장소의 `backend`에서 실행한다. 필요한 설치 방식만 선택하면 된다.

```powershell
uv run --locked uarc --libraries drivers
uv run --locked uarc --libraries radiolib
uv run --locked uarc --libraries search MPU9250
uv run --locked uarc --libraries install MPU9250@0.4.8
uv run --locked uarc --libraries github https://github.com/adafruit/Adafruit_BusIO 1.17.4
uv run --locked uarc --libraries zip 'C:\Downloads\library.zip'
uv run --locked uarc --libraries list
```

Arduino 목록은 24시간 캐시한다. `search MPU9250 --refresh`는 목록을 다시 받는다. 별도 보관 경로는 `uarc --libraries --directory build/virtual-libs drivers`처럼 지정한다. 이후 검사와 빌드에서는 동일한 폴더를 `--library-dir build/virtual-libs`로 넘긴다. 이미 받은 드라이버 ZIP이 모두 일치하면 검사와 빌드는 오프라인에서도 가능하다.

## 보드 없이 드라이버 확인

드라이버 4종을 설치하고 C++17을 지원하는 g++로 [독립 시험](../backend/scripts/check_virtual_hardware.py)을 실행한다. 이 시험에는 외부 펌웨어 저장소가 필요 없다.

```powershell
uv run --locked python scripts/check_virtual_hardware.py
```

| 가상 장치 | 시험에서 확인한 동작 | 한계 |
| --- | --- | --- |
| [I²C](../backend/bench/virtual/Wire.h) | 주소 지정, 레지스터 쓰기 및 연속 읽기, 반복 시작을 사용하는 드라이버 호출, 버퍼 초과, 없는 장치와 단절 시 NACK, 재연결 | 전기 신호, 클록 스트레칭, 버스 경합은 모사하지 않는다. |
| [SPI](../backend/bench/virtual/SPI.h) | 칩 선택과 충돌 감지, 연속 전송, 더미 바이트, BMP5xx 읽기, MS5611·SX1262·SX1276 장치 명령 | 클록 파형과 전기적 타이밍은 모사하지 않는다. |
| [UART](../backend/bench/virtual/Arduino.h) | `Serial`, `Serial1`, `Serial2`의 독립된 송수신 버퍼, 바이너리 전송, [모뎀](../backend/bench/virtual/Modems.h)의 8N1 입력 속도와 프레임 처리 | 포트당 각 방향 4,096바이트다. 모뎀 응답은 프레임 단위로 큐에 넣는다. |

[기본 센서 모델](../backend/bench/virtual/Devices.h)은 MPU9250·AK8963과 BMP581의 초기화, 리셋, 측정 범위, 갱신 주기와 상태 플래그를 처리한다. 기체 축 가속도와 각속도를 센서 축으로 바꾸고 드라이버가 설정한 범위에 따라 정수로 변환한다. 기압은 Pa 단위 입력을 24비트로 변환한다. [추가 모델](../backend/bench/virtual/SensorProfiles.h)도 설계의 프리셋에 따라 비행 펌웨어에 연결된다. [회로도 적용과 센서 25개 조합 시험](FLIGHT_SENSOR_INTEGRATION_KO.md)에서 선택 방법과 착륙·응답 시간 결과를 확인할 수 있다.

시험에는 [MPU9250](https://github.com/hideakitai/MPU9250) 0.4.8, [Adafruit BMP5xx](https://github.com/adafruit/Adafruit_BMP5xx) 1.0.2, Adafruit BusIO 1.17.4, Adafruit Unified Sensor 1.1.15를 사용한다. [설치 코드](../backend/app/avionics/libraries.py)의 배포본 해시와 일치하는 ZIP을 빌드 폴더에 새로 푼다. 같은 버전의 GitHub ZIP과 Arduino ZIP이 서로 다른 경우에도 두 파일을 보관할 수 있다. PC 검증 빌드는 고정된 Arduino ZIP을 사용한다.

다른 드라이버는 [C++ 시험 코드](../backend/bench/virtual/check.cpp)를 참고해 해당 장치의 레지스터나 UART 응답을 연결한다. 예를 들어 추가 I²C 장치는 `uarc::Registers`를 만들고 `Wire.attach(주소, 장치)`로 등록한다. 실제 드라이버가 접근하는 레지스터와 명령을 구현해야 한다. 라이브러리 설치만으로 임의의 하드웨어나 모든 Arduino API가 구현되지는 않는다.

## 펌웨어 비교 실행

기존 [PC 비교](AVIONICS_P0_KO.md)와 같은 방법으로 실행하되 양쪽을 모두 `--offline --virtual-drivers`로 빌드한다. 명령마다 비어 있는 빌드 경로를 사용한다. 원본 코드는 읽기만 한다.

```powershell
$flight = '../../발사대회/ESP32S3_FLIGHT_SINGLE'
$tag = Get-Date -Format 'yyyyMMdd-HHmmss'
$original = "build/virtual-original-$tag"
$candidate = "build/virtual-candidate-$tag"
$report = "build/virtual-report-$tag"
uv run --locked python scripts/build_avionics_bench.py $flight --offline --virtual-drivers --output $original
uv run --locked python scripts/build_avionics_bench.py $flight --offline --virtual-drivers --candidate --output $candidate
uv run --locked uarc --verify-avionics-offline ../examples/design.json --sensors ../examples/avionics-sensors.json --original $original --candidate $candidate --criteria ../examples/avionics-criteria.json --monte-carlo ../examples/monte-carlo.json --output $report
```

`--virtual-drivers`를 생략하면 기존 직접 입력 방식을 쓴다. 두 방식이 섞인 비교와 해당 옵션의 USB·보드 빌드는 거부한다. 펌웨어 비교에서는 가상 I²C를 사용하며 SPI와 UART는 독립 시험에서 확인한다. 제어기와 드라이버의 시간은 가상 표본에 맞춘다. 실제 센서 초기화 지연과 보드의 실시간 태스크는 별도 검증이 필요하다.

### 2026-12-22 초기 실행 결과

아래 수치는 착륙 판정과 Windows의 5 ms 응답 처리 변경 전의 기록이다. [최신 비교 결과](FLIGHT_SENSOR_INTEGRATION_KO.md)를 함께 참고한다.

독립 시험에서 I²C로 99,321.25 Pa, SPI로 98,765.50 Pa를 읽고 UART 바이너리 7바이트를 그대로 전달했다. 초기 구현에서 첫 표본을 드라이버의 범위 설정 전에 변환해 기울어진 정지 시험의 속도 오차가 8.26 m/s까지 커졌다. 변환 순서를 수정한 뒤 최댓값은 0.000605 m/s였다. [회귀 시험](../backend/tests/test_virtual_hardware.py)에 이 조건을 포함했다.

펌웨어 커밋 `995cddd7ff0acc1f74cc411bc277a79dd0653728`과 PC 후보를 같은 가상 드라이버로 비교했다. 146건의 시험을 재현하려면 위 마지막 명령을 아래 명령으로 바꾼다. `$data`는 기존 200 Hz 기록 또는 결과 ZIP의 `inputs/200Hz`를 가리킨다.

```powershell
$data = '../build/avionics/200Hz'
uv run --locked uarc --verify-avionics-offline "$data/nominal/design.uarc" --short-design "$data/short/design.uarc" --original $original --candidate $candidate --output $report --criteria ../examples/avionics-criteria.json --monte-carlo ../examples/monte-carlo.json --radios ../examples/radio --realtime --replay "$data/nominal/control.csv" --replay "$data/short/control.csv" --replay "$data/unarmed/control.csv" --replay "$data/stationary.csv"
```

| 검사 | 원본 | PC 수정 후보 |
| --- | ---: | ---: |
| 고정 입력·재부팅 시험 통과 | 20/37 | 37/37 |
| 시드 42에서 최고점 이후 250 ms 이내 1회 수락 | 15/20 | 20/20 |
| 기본 비행 EKF 고도·속도 RMSE | 26.84 m · 29.93 m/s | 2.91 m · 2.63 m/s |
| PC 응답 5 ms 초과 횟수, 기본·단축·비무장 순서 | 5 · 3 · 11 | 8 · 24 · 6 |
| 기존 직접 입력 로그와 모든 비교 필드가 일치한 재생 | 2/4 | 0/4 |

**종합 미통과로 종료 코드 2를 반환했다.** 원본의 기본·단축 재생에서 고도·속도와 EKF 수치가 변경됐다. 정수 센서 레지스터를 거치는 과정에서 발생하는 차이를 그대로 보고했다. 원본의 상태·명령 필드는 일치했다. 무장 비행의 착륙 상태 미도달과 원본 빌드에서 시험 입력·물리 출력을 함께 허용하는 설정은 남아 있다. 두 센서의 갱신이 함께 중단되면 두 빌드 모두 상승 중 1.600초에 비상 명령을 수락했다. 보드, 물리 출력과 무선 송신은 사용하지 않았다.
