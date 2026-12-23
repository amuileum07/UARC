# 에비오닉스 P0 재검증

> 아래는 초기 P0 기록이다. [이후의 착륙·5 ms 응답·센서 검증](FLIGHT_SENSOR_INTEGRATION_KO.md)에서 현재 PC 후보 결과를 확인할 수 있다.

2026-12-22에 `ESP32S3_FLIGHT_SINGLE`의 원본과 PC 전용 수정 후보를 비교했다. **수정 후보는 이번 P0 시험을 통과했다. 종합 판정은 미통과다.** 착륙 상태, 5 ms 응답 기한, 원본 빌드의 시험 입력 격리가 남아 있다. 실제 보드, USB, 무선 송신, 물리 출력은 사용하지 않았다.

## 무엇이 달라졌나

| 시험 | 원본 | [이전 PC 후보](AVIONICS_OFFLINE_KO.md) | 이번 PC 후보 |
| --- | ---: | ---: | ---: |
| 고정 입력·재부팅 시험 통과 | 20/37 | 35/37 | **37/37** |
| 명령 수락 후 재부팅 3조건에서 재수락한 경우 | 3건 | 2건 | **0건** |
| IMU·기압계 값 고정 감지와 복구 | 0/2 | 0/2 | **2/2** |
| 기본 비행 최고점 대비 가상 회수 명령 시차 | +22.5 ms | +27.5 ms | +142.5 ms |
| 단축 비행 시차 | +393.6 ms | +393.6 ms | +153.6 ms |
| 시드 42에서 최고점이 오기 전 명령 | 5/20 | 3/20 | **0/20** |
| 추가 시드 314159에서 최고점이 오기 전 명령 | 6/20 | 미실시 | **0/20** |

기존 [판정 기준](../examples/avionics-criteria.json)을 유지했다. 허용 시차는 시뮬레이션 최고점부터 250 ms까지다. 이 범위는 PC 회귀 시험용 가정이며 임무 승인 기준은 정해지지 않았다. 비무장 비행에서는 전 구간 명령이 없었다.

### 재부팅 직후 명령 중복

[PC 전용 가상 수신기](../backend/bench/offline/pc_guards.h)가 제어기의 모의 NVS와 별도 파일에 수락 기록을 남긴다. 한 시험 안에서 프로세스를 다시 시작하면 기록을 유지하고, 새 시험은 별도 임시 폴더에서 시작한다. 수락 기록을 읽을 수 없거나 기록 쓰기가 실패하면 새 요청을 거부한다. 정상 체크포인트, 기록 손상, 마지막 쓰기 실패를 각각 시험했다. 세 경우 모두 재부팅 전 1회, 재부팅 후 0회 수락했다.

이 결과는 수신기 기록이 독립적으로 남는다는 가정에 의존한다. 두 기록이 함께 사라지거나 기록 도중 전원이 끊기면 실제 동작 횟수를 보장할 수 없다. 수락 기록은 기구가 움직였다는 증거도 아니다. 실물에서는 수신 확인과 출력 계측이 별도로 필요하다.

### 센서 값 고정

읽기 성공 여부와 별개로 비행 중 IMU의 가속도·각속도 6개 값과 기압계의 원시 압력을 각각 비교한다. 해당 센서나 다른 센서에 변화 이력이 있고 같은 값이 200 ms 이상 이어지면 고정을 의심한다. 값이 달라질 때 정상 여부를 다시 확인한다. 두 센서가 처음부터 같은 값을 유지하는 정지 입력만으로는 고장을 구분할 수 없다. 실제 센서의 분해능, 갱신 주기와 잡음에 따른 오탐률은 미측정이다.

| 1.500초부터 2.000초까지 주입한 고장 | 첫 이상 표시 | 정상 표시 복귀 |
| --- | ---: | ---: |
| IMU 값 고정 | 1.700초 | 2.000초 |
| 기압계 값 고정 | 1.715초 | 2.015초 |

주입 전 정상 여부, 주입 중 감지 및 마지막 10주기의 이상 표시 유지, 종료 후 복귀를 확인했다. 읽기 자체가 끊기는 시험은 별도로 실행했다.

### 정상 비행의 명령 시점

[후보 생성 코드](../backend/app/avionics/candidate.py)는 최근 기압 고도와 측정 시각으로 하강을 확인한다. 상승을 관측한 뒤에는 정상적인 기압 표본이 있는 동안 타이머가 만료돼도 하강 확인을 기다린다. 시뮬레이터의 최고점 정보는 사후 판정에만 쓴다. 짧은 기압계 단절과 타이머 만료가 겹치는 경우도 [회귀 시험](../backend/tests/test_avionics_offline.py)에 포함했다.

바람·질량·항력을 바꾸고 센서 시드를 달리한 40개 표본에서 원본과 후보에 같은 입력 조건을 적용했다. 후보는 40건 모두 한 번씩 수락했다. [기존 표본](../examples/monte-carlo.json)의 시차는 +140.3~183.3 ms, [추가 표본](../examples/avionics-holdout.json)은 +132.1~182.1 ms였다. 센서 고장·지연 9종 중 일반 시간 기준을 적용하는 8종도 범위 안에 들었다. 센서 지연 100 ms 조건에서는 +242.5 ms로 상한까지 약 7.5 ms만 남았다.

**두 센서의 갱신이 함께 끊기는 경우에는 여전히 상승 중에 비상 명령이 나온다.** 원본과 후보 모두 1.600초에 수락했다. 당시 수직속도는 +23.4 m/s였고 해당 궤적의 최고점보다 1.091초 빨랐다. 기존 시험은 이 경우 고장 감지와 비상 사유를 검사한다. 비상 명령, 장시간 기압 단절, 재부팅 복구와 외부 PWM 요청에는 정상 비행 40건의 시점 결과를 적용할 수 없다.

## 종합 미통과 원인

- 모든 무장 비행이 시뮬레이터 지면 도달 시점에 `DEPLOYED`로 끝났다. 원본의 하강·착륙 상태 처리와 지면 도달 이후의 입력이 부족하다.
- PC에서 응답이 5 ms를 넘긴 횟수는 기본·단축·비무장 순서로 원본 4·6·29회, 후보 1·13·28회였다. 후보의 단축 비행에서는 제어 함수 측정 시간도 한 번 5 ms를 넘었다. 이 실행의 최댓값은 8.902 ms였다. PC 프로세스 간 통신과 Windows 스케줄링이 포함된 결과로 보드 실행 시간을 판단할 수 없다.
- 원본 빌드 설정에서 물리 출력과 시험 입력을 함께 허용한다. PC 후보에서 동시 활성화를 금지했으며 원본 저장소와 보드 이미지는 그대로 유지했다. 원본은 4개 기준 로그 총 7,064주기를 재현했다. 후보의 4개 로그는 기준과 달라 차이를 별도 기록했다.

## 재현과 결과 파일

시험 대상은 커밋 `995cddd7ff0acc1f74cc411bc277a79dd0653728`이다. 원본 파일 43개를 바이트 단위로 대조했다. 원본의 소스 식별값은 `b40381070a268d9963318c88af1a8ced617383025bc89b46e3cb27c03ea18622`, 후보는 `4660814c6f960620931756d1c11a7f490657cc63bc5b1b39b02d0e7c932ae043`이다. 각 결과의 `summary.json`에 실행 파일 해시와 설정, `candidate.diff`에 PC 후보 변경 내역이 있다.

Python 3.13, uv, C++17 컴파일러와 원본 소스가 필요하다. 아래 PowerShell 명령을 `backend`에서 실행한다. `$data`는 기존 200 Hz 시험 폴더 또는 결과 압축 파일의 `inputs/200Hz`를 가리킨다.

```powershell
$flight = '../../발사대회/ESP32S3_FLIGHT_SINGLE'
$data = '../build/avionics/200Hz'
$tag = Get-Date -Format 'yyyyMMdd-HHmmss'
$base = "build/p0-original-$tag"
$candidate = "build/p0-candidate-$tag"
uv run --locked python scripts/build_avionics_bench.py $flight --offline --output $base
uv run --locked python scripts/build_avionics_bench.py $flight --offline --candidate --output $candidate
uv run --locked uarc --verify-avionics-offline "$data/nominal/design.uarc" --short-design "$data/short/design.uarc" --original $base --candidate $candidate --output "build/p0-verification-$tag" --criteria ../examples/avionics-criteria.json --monte-carlo ../examples/monte-carlo.json --radios ../examples/radio --realtime --replay "$data/nominal/control.csv" --replay "$data/short/control.csv" --replay "$data/unarmed/control.csv" --replay "$data/stationary.csv"
uv run --locked uarc --verify-avionics-offline "$data/nominal/design.uarc" --original $base --candidate $candidate --output "build/p0-holdout-$tag" --criteria ../examples/avionics-criteria.json --monte-carlo ../examples/avionics-holdout.json
```

첫 실행은 146건, 추가 실행은 136건이다. 추가 실행에서는 고정 입력과 고장 시험을 반복하고 몬테카를로 시드를 바꿨다. 단축 비행, 실시간 대기, 무선 모의시험과 로그 재생은 첫 실행에만 포함했다. 각각 `index.html`과 `summary.json`을 생성하고 미충족 항목으로 종료 코드 2를 반환했다. `p0` 집계는 `passed` 종합 판정을 바꾸지 않는다.

## 외부 라이브러리 사용 범위

> 이 표는 첫 P0 시험 당시의 환경이다. 이후 [라이브러리 관리자와 가상 하드웨어](VIRTUAL_HARDWARE_KO.md)를 추가해 실제 MPU9250·BMP5xx 드라이버로 시험을 반복했다.

| 환경 | 지원 범위 |
| --- | --- |
| PlatformIO로 빌드하는 프로젝트 | [lib_deps](https://docs.platformio.org/en/latest/projectconf/sections/env/options/library/lib_deps.html)에 레지스트리 패키지, GitHub 저장소 주소와 태그·커밋, ZIP 주소를 지정하면 빌드 전에 의존성을 설치할 수 있다. [LoRa 브리지](../backend/bench/lora_bridge/platformio.ini)는 `jgromes/RadioLib@7.4.0`을 쓴다. |
| Arduino 개발 환경 | [IDE 라이브러리 매니저와 ZIP 설치](https://support.arduino.cc/hc/en-us/articles/5145457742236-Install-libraries-in-the-Arduino-IDE) 또는 [Arduino CLI의 lib install](https://docs.arduino.cc/arduino-cli/commands-reference/arduino-cli_lib_install/)을 별도로 사용할 수 있다. |
| UARC 데스크톱과 검증 벤치 | 앱에서 임의의 GitHub 주소나 ZIP을 받아 설치하는 기능은 없다. PC와 [USB 벤치](../backend/bench/esp32s3/platformio.ini)는 가상 드라이버를 사용한다. 실제 센서 드라이버를 시험하려면 해당 라이브러리의 하드웨어 호출을 모의 입력과 연결하는 어댑터가 필요하다. |
