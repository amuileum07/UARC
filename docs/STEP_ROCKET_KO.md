# 전체 로켓 STEP에서 비행까지

[예제 STEP](../examples/rocket.step)은 동체와 노즈콘, 핀 4개가 각각 다른 솔리드인 합성 기체다. [변환된 예제 설계](../examples/rocket.uarc)를 **설계 파일 열기**로 열면 Open CASCADE 설치 없이 치수를 바꾸고 F5로 비행을 실행할 수 있다.

## 데스크톱에서 사용하기

1. UARC를 연다. STEP 변환기와 격자 생성기, SU2가 없으면 처음 쓸 때 [자동으로 설치](#필요한-프로그램-자동-설치)된다. 배포용 실행 파일과 Python 버전에서 모두 같다.

2. 모터와 탑재물, 회수 장치, 재질, 발사 위치 및 기상 조건을 가져올 설계를 연다. 편집 중인 설계를 남겨두려면 먼저 저장한다.
3. **설계 → 프로젝트 → 파일에서 가져오기 → 전체 로켓 STEP 가져오기 → 전체 STEP 선택**에서 `.step` 또는 `.stp`를 연다. 장비 한 개를 추가할 때는 [CAD 질량 부품 추가](DESIGN_INPUTS_KO.md)를 사용한다.
4. 분류된 솔리드 번호와 치수, 재질, 추정 벽 두께, 제외한 내부 부품을 검토한다. 노즈 반경 오차와 재료 부피 차이가 큰 경우 원본 형상 및 입력값을 확인한다.
5. **적용 후 비행 실행**은 새 설계를 검증한 뒤 추정 공력 모델로 한 번 실행한다. 입력을 고치려면 **설계에 적용**을 선택하고 수정 후 F5를 누른다. 모터가 없거나 지형·기상 정보가 준비되지 않았다면 해당 설정을 먼저 완료한다. **취소**는 편집 중인 설계를 그대로 둔다.
6. 같은 패널의 **SU2 · 전체 기체 CFD 해석**을 펼치면 변환된 외부 형상으로 Gmsh 3차원 격자 생성과 SU2 RANS-SA 해석을 자동 실행할 수 있다. 오름차순 마하수 2~16개(0.05~3, 기본 `0.05, 0.1, 0.3, 0.5`), 핀 단면 형상(`평판 사각 단면`·`대칭 이중 쐐기`·`대칭 육각 베벨`, STEP에서 자동 인식한 단면으로 초기 선택), 격자 밀도(`빠른 확인`·`표준`·`세밀`), 최대 반복 횟수(400~10,000)를 지정한다. **해석 결과 미리보기**는 적용 전 수렴 지표와 압력·마찰 항력 분해표를 먼저 보여주고, **SU2 해석 후 비행 실행**은 해석된 항력표를 설계에 반영한 뒤 곧바로 비행 시뮬레이션을 실행한다. 실행 중 **해석 취소**로 하위 프로세스를 즉시 중단할 수 있다.
7. **로켓 전체 · 항력 · 실측값**에서 마하수별 전체·압력·마찰 항력계수, 압력중심(CP), 양력계수 기울기를 확인한다. SU2 결과가 적용된 설계에서는 **기체 항력 · SU2** 표와 **SU2 항력 해제** 버튼이 표시된다. 2D 측면도에 표시하는 CP는 Mach 0.3(해당 마하수가 없으면 가장 가까운 표본) 기준이고 CG는 모터를 뺀 기체의 무게중심이다. 두 위치 모두 꼬리에서 기수 방향으로 잰다.
8. **설계 파일 내보내기**로 새 `.uarc`를 저장한다. 변환된 부품과 원본 파일명, SHA-256, 기체 축, 후단 원점, 솔리드 번호, 변환 당시의 가정 및 SU2 항력표(핀 단면 형상, 젖음 면적, 형상·격자 해시, 솔버·Gmsh 버전, 최소 SICN, 마하수별 전체·압력·마찰 Cd·잔차)가 함께 저장된다. 저장된 `.uarc`는 Open CASCADE·Gmsh·SU2가 없는 환경에서도 그대로 열어 비행을 재실행할 수 있다. 이후 외형 치수(동체 외경·길이·위치, 노즈 형상·길이, 핀 평면형·두께·단면·개수)를 수정하면 기존 SU2 항력표가 자동 무효화되어 재해석이나 해제를 안내하며, 내부 탑재물 질량·벽 두께·재질 밀도·모터·발사 환경 변경은 기존 SU2 항력표를 유지한다.

SU2 표는 받음각 0° 기준이다. 비행 중에는 기본적으로 상대풍에 따라 [받음각 항력 보정](DESIGN_INPUTS_KO.md#받음각-항력-보정)을 적용한다. **기체 항력 · SU2**에서 보정을 켜거나 꺼도 격자와 압력항력표를 다시 계산할 필요는 없다.

### 동체·바닥 벽면 격자

**SU2 · 전체 기체 CFD 해석 → 동체·바닥 벽면 격자**에서 선택한다. 기본값은 **끄기**다. 기존 3차원 SA 해석과 저장된 항력표를 그대로 사용할 수 있다.

- **축대칭 SST + 3차원 핀 SA**는 동체와 바닥의 벽 가까이에 격자층을 추가하고 후류를 따로 계산한다. **축대칭 SA + 3차원 핀 SA**는 같은 격자에서 난류 모델만 바꾼다. 마하수마다 두 번 해석하므로 시간이 더 걸린다. 화면에서 반복 횟수를 직접 입력하지 않으면 각 해석의 한도는 4,500회다.
- **해석 결과 미리보기**의 바닥 압력 항력계수 표에서 기존 3차원 값과 새 축대칭 값을 비교한다. 두 값은 모두 최대 동체 단면적 기준 계산값이다. 후단 압력이 외부 정압보다 높으면 바닥 기여분이 음수가 될 수 있다. 바닥 항력은 동체 압력에 이미 포함된다.
- 두 해석이 수렴하고 축대칭 벽면의 최대 y+가 5 미만이어야 한다. 수렴하지 않으면 반복 한도를 늘리고, y+가 크면 더 촘촘한 격자를 선택한다. 결과를 저장하면 축대칭 격자 해시, 셀 수, 난류 모델, 압력 분해값과 수렴 기록도 함께 남는다.
- [비행시험 비교](SU2_BODY_VALIDATION_KO.md)에서 SST의 평균 오차가 가장 작았지만 짧고 가파른 보트테일은 마하 1.05와 1.2에서 오차가 커졌다. 핀이 동체 후류에 주는 영향, 배기 제트와 천이는 빠져 있다. 실제 비행 조건에 맞는 격자 민감도 확인이 필요하다.

### 아음속 SU2 결과 해석

표에 마하 1 미만의 값이 하나라도 있으면 기체 형상에 관계없이 결과 표 위와 명령행 보고서(`mass_properties.aerodynamics.notes`)에 경고가 한 번 표시된다. 기존 `.uarc`를 다시 열어도 같은 경고가 표시되며 저장한 항력계수는 바뀌지 않는다.

[NACA RM L53I01 비행시험과 비교](AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01)했을 때 보트테일이 없는 두 기체의 마하 0.9 전체 항력계수는 기존 SU2 3차원 세밀 격자에서 각각 32%, 59% 높았다. 이 차이는 두 시험 기체에서 관찰한 값이므로 다른 기체에 일괄 보정값으로 적용하지 않는다. 비행 내내 마하 0.7 이하이고 지원하는 형상이라면 아음속 모델(`subsonic_v2`)을 권장한다.

## 필요한 프로그램 자동 설치

아래 프로그램이 없으면 처음 쓸 때 공식 배포 파일을 내려받는다. 정해 둔 크기와 SHA-256이 맞을 때만 앱 데이터 폴더의 `tools`에 푼다(Windows 기본 위치 `%LOCALAPPDATA%\uarc\tools`). Python 환경과 PATH, 시스템 설정은 바꾸지 않는다. 지우려면 해당 폴더를 삭제한다. 파일이 손상되면 다음에 쓸 때 다시 설치한다.

| 프로그램 | 쓰는 곳 | 내려받는 곳 | 크기 | 라이선스 |
| --- | --- | --- | --- | --- |
| Open CASCADE 8.0.1.1.0 | STEP 변환 | [PyPI](https://pypi.org/project/cadquery-ocp-novtk/8.0.1.1.0/) | 50~70 MB (설치 후 175~400 MB) | Apache-2.0 (Python 바인딩), LGPL-2.1 (Open CASCADE) |
| Gmsh 5.0.0 | SU2 격자 생성 | [PyPI](https://pypi.org/project/gmsh/5.0.0/) | 40~50 MB (설치 후 80~105 MB) | AGPLv3+ |
| SU2 8.6.0 | CFD 해석 | [GitHub](https://github.com/su2code/SU2/releases/tag/v8.6.0) | 약 30 MB | LGPL-2.1 |

- 내려받는 동안 진행률을 표시하며 도중에 취소할 수 있다. 인터넷이 없는 곳에서 쓰려면 미리 한 번 변환하고 해석해 둔다.
- 세 프로그램은 UARC 배포 파일에 들어 있지 않고 별도 프로세스로 실행된다. 소스나 Python 버전을 쓰면서 Open CASCADE나 Gmsh를 직접 설치했다면 그것을 먼저 쓴다.
- Linux에서 Gmsh를 불러오려면 시스템 라이브러리가 필요하다. Ubuntu에서는 `sudo apt install libglu1-mesa libxft2 libxinerama1 libxcursor1 libgomp1`로 설치한다.
- 자동 설치와 변환, 해석 전체를 실제로 확인한 환경은 Windows다.

### SU2 자동 설치

SU2는 배포 압축 파일에서 `SU2_CFD` 하나만 `tools/su2-8.6.0`에 저장한다. 아래 명령으로 미리 설치할 수도 있다.

```powershell
uv run --locked uarc-data install-su2
```

- 찾는 순서는 `SU2_RUN` 환경 변수의 폴더, PATH, 자동 설치한 SU2다. `SU2_RUN`을 지정했는데 그 폴더에 SU2가 없으면 다른 SU2로 대신하지 않고 오류를 표시한다.
- Windows와 x86-64 Linux, macOS를 지원한다. macOS용은 Intel 빌드여서 Apple Silicon에서는 Rosetta 2가 필요하다. 실제 설치와 해석은 Windows에서만 확인했다. 그 밖의 환경에서는 SU2 8.x를 직접 설치하고 `SU2_RUN`을 지정한다.
- SU2의 Python 래퍼(`pysu2`)는 쓰지 않는다. PyPI에 없고 공식 배포판에도 컴파일된 모듈이 들어 있지 않다. 별도 프로세스로 실행하면 해석을 바로 취소할 수 있고 솔버 오류가 앱을 종료시키지 않는다.

## 자동 판정과 입력값

| 항목 | 변환 규칙 |
| --- | --- |
| 위치와 자세 | STEP 좌표를 미터로 환산한다. 원통면에서 축을 구하고 노즈 방향을 양의 축으로 정한다. 솔리드 이름이나 순서에 의존하지 않는다. |
| 동체 | 동축 원통을 후단부터 연결한다. 같은 구간의 안쪽 원통면으로 벽 두께를 구한다. 분할된 튜브와 지름이 다른 여러 원통을 지원한다. |
| 트랜지션·보트테일 | 원통 사이 또는 후단에서 지름이 변하는 구간을 9개 위치에서 자른다. 반경이 직선에서 1% 이내이고 양쪽 원통과 이어지면 원뿔대 공력면으로 만든다. 후단에서 좁아지면 `boattail`, 나머지는 `transition-번호`가 된다. 벽 두께도 같은 위치에서 잰다. 한 구간은 솔리드 하나로 구성해야 한다. |
| 노즈콘 | 동체에 연결된 외피를 20개 위치에서 자른다. 원뿔, 오자이브, 타원, 포물선, LV-Haack, von Kármán 중 반경 오차가 가장 작은 프로파일을 선택한다. 반경 RMS 오차를 동체 반경으로 나눈 값이 2.5%를 넘으면 중단한다. |
| 핀 | 동체 밖으로 돌출된 연결 영역을 찾아 폭 방향 15개 단면의 앞전·뒷전과 시위 방향 두께 분포를 분석한다. 같은 위치에 등간격으로 배치된 동일한 방사형 핀 3개 이상이 필요하다. 평면형은 사다리꼴(삼각 핀 포함)과 타원형을 지원하며, 사다리꼴 핀의 단면은 평판 사각(`square`), 대칭 이중 쐐기(`double_wedge`), 대칭 육각 베벨(`hexagonal`), 곡면 대칭 에어포일(`airfoil`), 그 밖의 대칭 다면 단면(`beveled`)으로 판별한다. 두께는 일정하거나 스팬 방향으로 직선으로 변할 수 있다. 측정한 두께 분포(`fin_profile`)로 질량과 관성을 계산하고, 표시하는 두께는 스팬 중앙의 최댓값이다. |
| 질량과 관성 | 동체·노즈·핀에 기존 설계의 같은 종류 재질을 적용한다. 대응 재질이 없으면 동체 또는 첫 체적 밀도 재질을 사용한다. 내벽을 인식하지 못하면 속이 찬 부품으로 취급한다. 인식한 솔리드의 원본 재료 부피와 근사 부피를 비교하며 5% 초과 차이는 별도로 알린다. |
| 내부 부품 | 별도 내부 솔리드는 번호를 표시하고 계산에서 제외한다. 기존 설계의 탑재물, 줄, 낙하산, 회로, 모터와 탱크를 유지한다. 기존 장착 위치를 새 길이에 맞게 확인한다. 모터 노즐 출구는 동체 후단으로 옮긴다. |
| 교체되는 값 | 기존 동체·공력면·CAD 부품과 질량·무게중심·관성 보정, 추가 항력표를 제거한다. 수동 항력 곡선은 자동 모드에서 사용하지 않는다. 새 기체에 맞는 실측값과 표면 거칠기는 다시 입력한다. |

[STEP 변환기](../backend/app/importers/step_rocket.py)는 다음 순서로 형상을 검사하고 조건을 만족하는 첫 번째 [공력 모델](AERODYNAMICS.md)을 적용한다.

1. `compressible_v1`(마하 0–3)은 원뿔형 노즈콘, 지름이 일정한 동체 등 압축성 모델의 조건을 확인한다. 핀의 공력 단면은 대칭 이중 쐐기로 가정한다.
2. `transonic_v1`(마하 0–1.2)은 압축성 모델을 적용할 수 없을 때 검사한다. 지원 범위 안에서 핀 가장자리와 핀·동체 간섭, 파동 항력, 기저 항력 증가를 반영한다.
3. `subsonic_v2`(마하 0–0.7)는 천음속 모델이 지원하지 않는 타원형 노즈 등의 형상에 적용한다. 이 모델의 조건에도 맞지 않으면 변환을 중단한다.

보트테일의 바닥항력 감소는 [간이 추정](AERODYNAMICS.md#existing-subsonic-model-subsonic_v1-equations-and-sources)이며, 반각 9° 이하의 보트테일은 공개 비행시험과 비교했다. 앞쪽이 가늘고 뒤쪽이 굵은 확대부의 추정은 검증하지 않았다.

SU2 전체 기체 CFD(`su2_rans_sa_v1`)를 실행하면 동일한 방사형 핀 1세트(3~16개)와 노즈 꼭짓점·전방 충격파·핀·기저 후류를 세분화한 `1/(2n)` 대칭 구간 외부 유동 격자를 Gmsh로 생성하고, 기준 대기(288.15 K, 101,325 Pa)·받음각 0°·닫힌 후단 조건에서 SU2 8.x 3D RANS(Spalart–Allmaras)로 계산한 3차원 압력항력(`forces_breakdown.dat`)에 NACA-793 / Barrowman 압축성 난류 마찰항력을 결합해 기존 자동·수동 항력과 추가 항력표를 대체한다.

각 마하수는 최소 300회 이상 반복, 마지막 60회 구간에서 `log₁₀ RMS(ρ) ≤ -4.5`, 초기 대비 잔차 감소 `≥ 1.5`, `Cd 변동폭 ≤ 0.5%`를 모두 만족해야 통과한다. 미달하면 같은 기준을 두고 시간 간격만 줄여 한 번 다시 계산한다. 비행 중에는 마하수별 3차원 CFD 압력항력을 선형 보간하고 비행 고도의 순간 레이놀즈수(`Re_D(t)`)와 등가 모래 거칠기(`ks`)에 따른 압축성 난류 마찰항력을 실시간 합산해 연소 중·연소 후에 동일하게 적용하며, 첫 마하수 미만은 첫 압력항력을 유지하고 최고 마하수를 넘으면 계산을 중단한다. CP와 양력계수 기울기는 비행 계산과 같은 RocketPy 공력면에서 산출한다.

## 입력 제한

- 원통면이 보존된 닫힌 솔리드로 내보낸다. 분리된 조립체와 합쳐진 단일 솔리드를 모두 지원한다. 직경 단차, 곡면 트랜지션, 캠버나 한쪽 베벨이 있는 핀, 직경 변화 구간에 걸친 핀은 이유를 표시하고 거부한다. 모터 노즐 돌출, 경사진 핀, 별도 외부 돌출물도 판정에 실패할 수 있다. 필요한 경우 외부 형상만 담은 STEP을 따로 만든다. SU2 자동 격자는 원통과 원뿔형 트랜지션·보트테일로 이어진 동체, 등간격 방사형 핀 1세트(3~16개, 사각·이중 쐐기·육각 베벨), 닫힌 기저면을 가정하며 배기 플룸과 자연 층류-난류 천이는 포함하지 않는다. 보트테일이 있으면 SU2는 항력 감소를 실험보다 크게 예측한다([비교 결과](AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01)). 에어포일·복합 베벨 핀은 세 단면 중 근사할 형상을 직접 골라야 해석을 시작한다.
- 파일은 최대 16 MiB, 솔리드 128개, 개별 솔리드당 삼각형 20,000개, 전체 100,000개다. 변환 프로세스 시간 제한은 60초다. 곡면 메시가 한도를 넘으면 선형 편차를 0.025 mm에서 최대 0.2 mm까지 단계적으로 늘려 재시도한다. SU2 격자는 노드 50~500,000개, 사면체 셀 100~2,500,000개, 격자 생성 120초, 마하수당 솔버 900초 한도로 실행된다.
- 원본 재료, 추력, 탑재물, 배선과 낙하산 전개 조건은 형상으로 결정할 수 없다. 실제 기체의 입력값을 확인한다. 천음속·초음속 비행에서는 CAD에 모따기가 생략된 평판 사각 핀 대신 실제 가공 단면(`double_wedge` 또는 `hexagonal`)을 선택해야 앞전 이탈 충격파에 의한 과대 추정을 피할 수 있다.

## 명령행에서 재현하기

`backend` 폴더에서 실행한다. 출력 파일이 이미 있으면 다른 이름을 지정한다. `import-step-rocket`은 추정 공력 설계를 저장하고, `su2-rocket`은 STEP(또는 이미 변환된 `.uarc`)에서 Gmsh 격자 생성과 SU2 CFD까지 마친 `.uarc`를 저장한다(`--fin-section square|double_wedge|hexagonal` 선택 가능).

```powershell
uv run --locked uarc-data import-step-rocket ../examples/rocket.step --template ../examples/design.json --output build/converted.uarc
uv run --locked uarc --simulate build/converted.uarc --design

uv run --locked uarc-data su2-rocket ../examples/rocket.step --template ../examples/design.json --fin-section double_wedge --mach 0.3 0.8 1.05 1.5 2.5 --output build/rocket-su2.uarc
uv run --locked uarc --simulate build/rocket-su2.uarc --design

uv run --locked uarc-data su2-rocket ../examples/rocket.uarc --body-layers SST --fin-section double_wedge --level preview --mach 0.9 1.2 --iterations 4500 --output build/rocket-sst.uarc
```

예제는 지름 50 mm, 동체 길이 600 mm, 원뿔 노즈 길이 200 mm, 핀 폭 65 mm, 뿌리·끝 시위 120 mm와 60 mm로 변환된다. Mach 0.3에서 압축성 추정 모델의 연소 중·연소 후 항력계수는 약 0.4058과 0.4361이며 CP는 후단에서 167.3 mm다. 같은 외형을 대칭 이중 쐐기 핀(`--fin-section double_wedge`)과 표준 격자(1/8 대칭 구간, 노드 9,704개, 사면체 셀 40,471개) 및 SU2 8.6.0으로 해석하면 Mach `0.3, 0.8, 1.05, 1.5, 2.5`에서 `Cd`는 각각 약 `0.4619, 0.4273, 0.5556, 0.4448, 0.3296`이다([정량 검증 표](AERODYNAMICS.md#transonic-and-supersonic-validation-audit-2026-12-25) 참고).

[시험 형상 생성기](../backend/scripts/create_step_example.py)로 기체를 회전하거나 한 솔리드로 합치거나 핀 단면(`--fin-section double_wedge|hexagonal|airfoil|beveled`)과 끝단 두께(`--tip-thickness`, mm)를 바꾸고, 보트테일(`--boattail`)이나 트랜지션(`--transition`)을 더해 볼 수 있다. 인식 결과는 이 합성 형상으로 검증했으며 실제 설계 도구에서 내보낸 다양한 STEP으로는 아직 검증하지 않았다. [STEP 회귀 테스트](../backend/tests/test_step_rocket.py), [SU2 회귀 테스트](../backend/tests/test_su2.py), [고마하수 검증 스크립트](../backend/scripts/validate_su2_highspeed.py)는 핀 단면 자동 판정, 압력·마찰 분해, 고도별 레이놀즈수 보정, 외형 수정 시 해시 무효화, 브리지 취소 및 NACA 자유비행·풍동·RASAero II 벤치마크 비교를 검사한다.

```powershell
uv run --locked --with cadquery-ocp-novtk==8.0.1.1.0 python scripts/create_step_example.py build/wedge.step --rotated --fused --fin-section double_wedge
uv run --locked --with cadquery-ocp-novtk==8.0.1.1.0 python scripts/create_step_example.py build/boattail.step --boattail --transition --fin-section airfoil
uv run --locked --with cadquery-ocp-novtk==8.0.1.1.0 --with gmsh python -m unittest tests/test_step_rocket.py tests/test_su2.py -v
uv run --locked --with cadquery-ocp-novtk==8.0.1.1.0 --with gmsh python scripts/validate_su2_highspeed.py --output ../docs/validation/su2_highspeed_audit.json
uv run --locked --with gmsh python scripts/validate_su2_boattail.py --output ../docs/validation/su2_boattail_audit.json
```
