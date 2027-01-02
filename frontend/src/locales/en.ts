/**
 * English text by its Korean source string. `{0}` stands for the first value.
 * `i18n.test.mjs` reports missing, unused and mismatched entries.
 */
export const en: Record<string, string> = {
  "착륙 속도": "Landing speed",
  "추진 상승": "Powered ascent",
  "관성 상승": "Coast",
  "자유 하강": "Free descent",
  "낙하산 하강": "Under canopy",
  비행: "Flight",
  시작: "Start",
  "레일 이탈": "Rail exit",
  "모터 점화": "Ignition",
  "연소 종료": "Burnout",
  "{0} 신호": "{0} trigger",
  "{0} 전개": "{0} opens",
  착륙: "Landing",
  "계산 종료": "End of simulation",
  "비행 시점": "Flight camera",
  측면: "Side",
  상공: "Overhead",
  "기체 추적": "Follow",
  "기체 시점": "Onboard",
  "기체와 낙하산은 실제 크기보다 확대해 표시합니다.":
    "The rocket and parachutes are drawn larger than life.",
  "기체 형상을 표시할 수 없어 위치를 점으로 표시합니다.":
    "Unable to display the rocket model. A dot marks its position.",
  "발사점 기준 고도": "Height above launch",
  지표면까지: "Terrain clearance",
  "지면 속도": "Ground speed",
  "수직 속도": "Vertical speed",
  가속도: "Acceleration",
  마하수: "Mach number",
  받음각: "Angle of attack",
  "수직축 기울기": "Tilt from vertical",
  동압: "Dynamic pressure",
  "대기 속도": "Airspeed",
  "비행 재생": "Flight replay",
  "이전 이벤트": "Previous event",
  "다음 이벤트": "Next event",
  "재생 속도": "Playback speed",
  "기준 평면까지": "Above flat ground",
  "이전 실행에 없는 계기값은 —로 표시합니다. 동일 입력으로 재실행하면 기록됩니다.":
    "Missing readings from older runs appear as —. Rerun with the same inputs to record them.",
  "3자유도는 기체 자세와 받음각을 계산하지 않습니다.":
    "3 DOF flights do not resolve attitude or angle of attack.",
  "낙하산 전개 후 자세는 마지막 계산값입니다. 낙하산 모양은 전개 상태를 나타냅니다.":
    "After deployment the model holds the last computed attitude. The canopy illustrates deployment status.",
  "지도에서 분리된 하단은 점으로, 연결줄은 선으로 표시합니다.":
    "On the map, a separated lower stage is a dot and the cord is a line.",
  "비행 이벤트": "Flight events",
  "비행 그래프": "Flight graph",
  확대: "Zoom in",
  축소: "Zoom out",
  "전 구간": "Full range",
  "비교점 지정": "Set reference",
  "비교점 해제": "Clear reference",
  "표시 구간으로 이동": "Jump to visible interval",
  // Recovery validation and measured wind
  "후속 구간 시간 오차 (전 / 후, s)":
    "Later band timing MAE (before / after, s)",
  "첫 두 구간의 시간 비율을 이후 구간에 적용해 100 m당 평균 절대 오차를 비교합니다.":
    "Apply the time ratio from the first two bands to later bands and compare mean absolute error per 100 m.",
  "마지막 위치로 갱신한 착륙 예상점 · 동 {0} m, 북 {1} m (착륙 오차 미산정)":
    "Landing estimate from last fix · {0} m east, {1} m north (touchdown unscored)",
  "하강 중 동쪽 풍속 변화량": "Eastward wind change during descent",
  "하강 중 북쪽 풍속 변화량": "Northward wind change during descent",
  "풍속 변화 시간": "Wind change duration",
  "변화량은 첫 낙하산이 완전히 펴진 뒤 설정 시간 동안 선형으로 더한 다음 유지합니다. 변화가 없으면 0을 쓰세요.":
    "After the first canopy opens fully, add the change linearly over the specified duration, then hold it. Set both changes to zero for steady conditions.",
  "바람 전환 높이": "Wind transition height",
  "상층 풍속 표준편차": "Wind standard deviation aloft",
  "낙하산별 독립 표본": "Sample each parachute independently",
  "관측 보정 높이": "Wind blending height",
  "관측 풍속 동쪽 성분": "Observed eastward wind",
  "관측 풍속 북쪽 성분": "Observed northward wind",
  "발사장 실측 바람 적용": "Use measured launch-site wind",
  "발사대 부근 풍속": "Wind near the pad",
  "동쪽과 북쪽으로 부는 바람이 양수입니다. 발사대에서 관측값에 맞추고 보정 높이까지 차이를 선형으로 줄입니다. 장소나 시각을 바꾸면 관측값을 다시 확인하세요.":
    "Positive components blow east and north. The correction matches the observation at the pad and fades linearly to zero at the blending height. Recheck the measurement when changing site or time.",
  "선택 열 chute_signal과 chute_open에는 각각 신호와 완전 전개 시점에 낙하산 이름을 한 번씩 적으세요. descent_mass_kg에는 하강 질량을 넣을 수 있습니다.":
    "In optional chute_signal and chute_open columns, enter each canopy name once at its trigger and full opening. Use descent_mass_kg to specify the suspended mass.",
  "기록상 착륙점": "Recorded touchdown",
  "착륙 표본의 좌표별 중앙값 기준 반경":
    "Radii around the coordinate-wise median of simulated landings",
  " (포함)": " (inside)",
  " (미포함)": " (outside)",
  "원은 계산 표본의 분포입니다. ×는 정지가 관측된 경우의 추정 착륙점입니다. 실제 포함 확률은 별도 비행으로 검증해야 합니다.":
    "Circles show the simulated sample distribution. A cross marks inferred touchdown when the track settles. Verify coverage on independent flights.",
  "추정 면적 적용": "Apply estimated area",
  "하강 기록 검증": "Descent validation",
  "착륙 추정": "Touchdown inferred",
  "하강 위치 없음": "No descent fix",
  "착륙 미확인": "Touchdown unconfirmed",
  "마지막 위치 기록 {0} s · 발사대 기준 {1} m":
    "Last fix at {0} s · {1} m relative to pad",
  "최고점 수평 차이 {0} m": "Apogee horizontal separation {0} m",
  "착륙 위치 차이 {0} m": "Landing separation {0} m",
  "마지막 동일 고도 위치 차이 {0} m":
    "Separation at last observed height {0} m",
  "GPS 공백 {0}회 · 제외 위치 {1}개 · 비교할 수 없는 값은 —로 표시합니다.":
    "GPS gaps {0} · rejected fixes {1} · — indicates an unavailable comparison.",
  "하강 중 갱신한 착륙 위치의 오차 (m)":
    "Landing error after descent updates (m)",
  "하강 중 갱신한 마지막 관측 고도의 위치 오차 (m)":
    "Error at last observed height after descent updates (m)",
  "갱신 고도 (m)": "Update height (m)",
  "기록 종료까지 (s)": "To end of log (s)",
  "기준 궤적": "Nominal trajectory",
  "위치만 반영": "Position only",
  "위치·하강·바람 반영": "Position, sink and drift",
  "낙하산 전개 후에도 GPS 이동 반영":
    "GPS drift retained across canopy deployment",
  "전개 시 초기화하면 {0} m": "Reset at opening would give {0} m",
  "연속된 두 구간에서 계산과 GPS 이동이 크게 달라 낙하산 전개 후에도 GPS 이동을 반영했습니다. 시간과 하강 거리에 따라 반영 비율을 줄입니다.":
    "The model disagreed with GPS drift in two consecutive intervals. The forecast keeps part of the GPS drift across canopy deployment, gradually reducing its weight with time and altitude loss.",
  "갱신 좌표 (동, 북)": "Updated position (east, north)",
  "예상 경로가 지형 자료 밖으로 나가 일부 갱신을 계산하지 못했습니다. 발사장에서 지형 조회 반경을 넓히고 다시 실행하세요.":
    "A predicted path left the terrain data, so some updates are missing. Increase the terrain radius under Launch site and run again.",
  "각 고도까지의 기록만 사용한 사후 재생입니다. 발사 전 예측과 구분하세요.":
    "Replay uses observations only through each update. Assess preflight predictions separately.",
  "낙하산별 하강 속도와 유효 항력 면적":
    "Sink speed and effective drag area by canopy",
  "계산 신호 / 전개 (s)": "Simulated signal / open (s)",
  "실측 신호 / 전개 (s)": "Observed signal / open (s)",
  "계산 / 실측 (m/s)": "Model / observed (m/s)",
  "입력 / 추정 CdA (m²)": "Input / estimated CdA (m²)",
  "시각은 각 기록의 원래 시계 기준입니다. 두 구간 이상에서 추정하며 하강 질량이 없으면 계산 질량을 사용합니다. 적용 전 전개 구간과 질량을 확인하고 다른 비행에서 검증하세요.":
    "Times use each source clock. Estimates require at least two bands and default to simulated mass. Check deployment intervals and mass before applying. Validate on another flight.",
  "100 m 구간별 하강 시간과 이동 속도 차이":
    "Descent times and drift differences in 100 m bands",
  "고도 구간 (m)": "Height band (m)",
  "계산 / 실측 (s)": "Model / observed (s)",
  "수평 차이 (m)": "Horizontal gap (m)",
  "실측 − 계산 (동, 북 m/s)": "Observed − model (east, north m/s)",
  // App.tsx
  "지도 엔진을 불러오는 중…": "Loading the map engine…",
  "배치를 복원하지 못해 기본 배치를 사용합니다.":
    "Could not restore the layout; using the default.",
  "배치를 저장할 수 없습니다.": "Could not save the layout.",
  " · 수정됨": " · Edited",
  "실행 취소": "Undo",
  "다시 실행": "Redo",
  저장: "Save",
  "{0} · 클릭하면 작업 · 문제를 엽니다.":
    "{0} · Click to open Jobs · Problems.",
  "실행 불가 · {0}": "Cannot run · {0}",
  "{0} · 클릭하면 로켓 설계를 엽니다.":
    "{0} · Click to open the rocket design.",
  "주의 · {0}": "Caution · {0}",
  "↗ 시뮬레이션 실행": "↗ Run simulation",
  "작업 공간": "Workspace",
  설계: "Design",
  발사장: "Launch site",
  분석: "Analysis",
  "배치 초기화": "Reset layout",
  "기체 좌표: tail → nose": "Body axis: tail → nose",
  "지형 지면": "Terrain ground",
  "평면 지면": "Flat ground",
  "{0} 실행 중": "{0} running",
  "Python 계산 엔진에 연결하고 있습니다…": "Connecting to the Python engine…",
  "UARC 데스크톱 앱에서 실행하세요:": "Run this in the UARC desktop app:",

  // useEnvironmentSync.ts
  "AWS 기본 지형을 가져오지 못했습니다. 네트워크를 확인하고 다시 가져오거나 다른 소스를 선택하세요.":
    "Could not fetch the default AWS terrain. Check the network and fetch it again, or choose another source.",
  "기상 자동 갱신 실패: {0} 시각 · 기상에서 다시 가져오세요.":
    "Automatic weather update failed: {0} Fetch it again under Time · Weather.",
  "지형 조회 전에 좌표 기준을 WGS84로 지정해 주세요. 기존 좌표는 자동 변환하지 않습니다.":
    "Set the coordinate datum to WGS84 before fetching terrain. Existing coordinates are not converted automatically.",
  "조회 중 발사 환경이 변경되어 지형을 적용하지 않았습니다. 다시 가져오세요.":
    "The launch environment changed during the request, so the terrain was not applied. Fetch it again.",

  // workspace.tsx
  "저장하지 않은 편집 내용을 바꿀까요?": "Replace your unsaved edits?",
  "편집 중인 입력을 적용하거나 수정한 뒤 저장하세요.":
    "Apply or correct the input you are editing, then save.",

  // components/Alerts.tsx
  닫기: "Close",

  // components/ConfigFields.tsx
  "자동 · 미지정": "Automatic · not set",
  "사용 안함": "Off",
  최고점: "Apogee",
  "하강 중 지정 AGL 고도 (m)": "AGL altitude during descent (m)",
  "단일 값": "Single value",
  파일: "File",
  "이름으로 지정": "By name",
  "수치 표": "Numeric table",
  "주축 3성분": "3 principal components",
  "전체 6성분": "All 6 components",
  "성분별 값 · 구간": "Per component · range",
  "직접 지정": "Custom",
  "{0}: 표의 변경 내용을 적용하세요.": "{0}: apply the changes to the table.",
  "{0} · 각 행에 x, y": "{0} · x, y on each row",
  "숫자 두 열을 붙여넣을 수 있습니다. x는 증가 순서, 최대 4096행입니다.":
    "You can paste two numeric columns. x must increase; at most 4096 rows.",
  "표 적용": "Apply table",
  미지정: "Not set",
  "{0} 매핑 삭제": "Delete the {0} mapping",
  삭제: "Delete",
  "추가할 변수 이름": "Variable name to add",
  "매핑 추가": "Add mapping",
  "파일 선택 중 설계가 바뀌었습니다. 다시 선택하세요.":
    "The design changed while you were choosing a file. Choose it again.",
  "{0} 값": "{0} value",
  "선택 중…": "Choosing…",
  "자료 파일 선택": "Choose data file",
  "시간 (s), 추력 (N)": "Time (s), thrust (N)",
  "고도 (m ASL), 값 ({0})": "Altitude (m ASL), value ({0})",
  "시간 (s), 값 ({0})": "Time (s), value ({0})",
  "평균 (Pa)": "Mean (Pa)",
  "표준편차 (Pa)": "Standard deviation (Pa)",
  상관계수: "Correlation",
  "시작 (s)": "Start (s)",
  "종료 (s)": "End (s)",
  "연소 시간 (s)": "Burn time (s)",
  "총 임펄스 (N·s)": "Total impulse (N·s)",
  "이 값의 입력 형식을 확인하세요.": "Check the input format of this value.",
  "설정 정의를 불러올 수 없습니다.": "Could not load the settings definition.",

  // components/DesignJson.tsx
  "고급 입력 · 모든 설정과 추력 곡선. 적용 전에 Python 스키마로 검증합니다.":
    "Advanced input · all settings and thrust curves. The Python schema validates them before they are applied.",
  "설계 JSON": "Design JSON",
  "검증 후 적용": "Validate and apply",
  "JSON 편집 내용을 버릴까요?": "Discard your JSON edits?",
  "현재 설계 다시 읽기": "Reload current design",

  // components/ErrorBoundary.tsx
  "화면 오류가 발생했습니다. 앱을 다시 열어 저장된 설계를 불러오세요. 저장하지 않은 변경은 복구되지 않을 수 있습니다.":
    "The interface hit an error. Reopen the app and load your saved design. Unsaved changes may not be recoverable.",

  // components/Fields.tsx
  "{0}: 유효한 수를 입력하세요.": "{0}: enter a valid number.",
  "유효한 수를 입력하세요.": "Enter a valid number.",

  // components/ProjectName.tsx
  "로켓 프로젝트 이름": "Rocket project name",
  "Enter로 적용 · Esc로 취소": "Enter to apply · Esc to cancel",
  "{0} · 이름 변경": "{0} · rename",
  "클릭하여 프로젝트 이름 변경": "Click to rename the project",

  // components/ViewMenu.tsx
  보기: "View",

  // lib/analysis.ts
  기압계: "Barometer",
  가속도계: "Accelerometer",
  자이로스코프: "Gyroscope",
  "알 수 없는 센서입니다.": "Unknown sensor.",

  // lib/assembly.ts
  "구속할 부품을 찾을 수 없습니다.": "Could not find the part to constrain.",

  // lib/edit.ts
  "부품 목록에서 삭제할 항목을 선택하세요.":
    "Select the item to delete in the part list.",
  "새 로켓": "New rocket",
  "새 설계": "New design",
  "예제 로켓 열기": "Open example rocket",
  "부품 없음": "No parts yet",
  "화면 맞춤": "Fit view",
  "선택한 부품이 보이도록 내부를 함께 표시합니다.":
    "Internals are shown so that the selected part is visible.",
  "CAD 부품은 형상·질량·관성만 계산합니다. 비행하려면 부품 추가에서 동체·노즈를 더하거나, 기체 전체 파일이면 전체 로켓 STEP 가져오기를 사용하세요.":
    "A CAD part provides only shape, mass and inertia. To fly, add a body tube and nose cone under Add part, or use Import whole rocket STEP for a file of the complete airframe.",
  "비행하려면 부품 추가에서 동체나 노즈를 더하세요.":
    "To fly, add a body tube or nose cone under Add part.",
  "프로젝트 패널에서 부품을 추가하거나 STEP·STL 파일을 가져오면 여기에 표시됩니다.":
    "Add parts or import a STEP or STL file in the Project panel to see them here.",
  "동체나 노즈 같은 외형 부품을 추가하세요.":
    "Add an airframe part such as a body tube or nose cone.",
  "외형 부품을 추가하면 항력을 계산합니다.":
    "Drag is calculated once you add an airframe part.",
  "유효한 위도·경도를 선택하세요.": "Choose a valid latitude and longitude.",

  // lib/forms.ts
  "설정 정의를 찾을 수 없습니다: {0}": "Settings definition not found: {0}",
  "표는 2~4096행이어야 합니다.": "The table must have 2 to 4096 rows.",
  "{0}행: 두 개의 유효한 숫자가 필요합니다.":
    "Row {0}: two valid numbers are required.",
  "첫 번째 열은 중복 없이 증가해야 합니다.":
    "The first column must increase without repeats.",
  "평판 사각 단면": "Flat plate, square section",
  "평판 · 둥근 앞뒤 가장자리": "Flat plate, rounded edges",
  "대칭 이중 쐐기 (다이아몬드)": "Symmetric double wedge (diamond)",
  "대칭 육각 베벨 (앞·뒤 모따기)":
    "Symmetric hexagonal bevel (leading and trailing)",
  "대칭 에어포일·곡면": "Symmetric airfoil or curved",
  "복합 베벨": "Compound bevel",
  공력면: "Aerodynamic surface",
  이름: "Name",
  위치: "Position",
  "축 외 위치": "Off-axis position",
  길이: "Length",
  "바깥 반경": "Outer radius",
  두께: "Thickness",
  질량: "Mass",
  반경: "Radius",
  "루트 코드": "Root chord",
  "팁 코드": "Tip chord",
  스팬: "Span",
  "후퇴 길이": "Sweep length",
  후퇴각: "Sweep angle",
  캔트각: "Cant angle",
  "핀 개수": "Number of fins",
  "기체 반경": "Body radius",
  "밑면 반경": "Base radius",
  "앞쪽 반경": "Fore radius",
  "뒤쪽 반경": "Aft radius",
  "형상 지수": "Shape exponent",
  "끝단 둔화 비율": "Tip bluntness ratio",
  "노즈 형상": "Nose shape",
  밀도: "Density",
  재질: "Material",
  "실측 질량": "Measured mass",
  "관성 텐서": "Inertia tensor",
  질량중심: "Center of mass",
  "실측 기체 값": "Measured airframe values",
  "수납 반경": "Packed radius",
  "수납 길이": "Packed length",
  "원단 면적": "Canopy area",
  "부착 위치": "Attachment position",
  "줄 질량": "Line mass",
  "줄 전체 길이": "Total line length",
  "전개 지연": "Deployment delay",
  "항력 계수": "Drag coefficient",
  "낙하산 전개": "Parachute deployment",
  "전개 조건": "Deployment trigger",
  "실측 Cd·A": "Measured Cd·A",
  "전개 판정 주파수": "Trigger sampling rate",
  "기압 센서 잡음": "Pressure sensor noise",
  높이: "Height",
  기공률: "Porosity",
  "발사 경사각": "Launch inclination",
  방위각: "Heading",
  "레일 길이": "Rail length",
  "최대 계산 시간": "Maximum simulated time",
  "최대 시간 간격": "Maximum time step",
  "최소 시간 간격": "Minimum time step",
  "초기 비행 상태": "Initial flight state",
  "최고점에서 계산 종료": "Stop at apogee",
  "상대 오차 허용값": "Relative tolerance",
  "절대 오차 허용값": "Absolute tolerance",
  "이벤트 사이 계산 허용": "Allow steps past events",
  "상세 계산 로그": "Verbose solver log",
  "운동 방정식": "Equations of motion",
  "ODE 계산기": "ODE solver",
  자유도: "Degrees of freedom",
  "반복 횟수 (2~500)": "Number of runs (2–500)",
  "난수 시드": "Random seed",
  "동쪽 풍속 표준편차": "East wind standard deviation",
  "북쪽 풍속 표준편차": "North wind standard deviation",
  "기체 질량 표준편차": "Airframe mass standard deviation",
  "항력 계수 표준편차": "Drag coefficient standard deviation",
  추력: "Thrust",
  "노즐 반경": "Nozzle radius",
  "노즐 위치": "Nozzle position",
  "건조 질량": "Dry mass",
  "건조 관성 텐서": "Dry inertia tensor",
  "연소 시간": "Burn time",
  "연소 시간·총 임펄스 재조정": "Rescale burn time and total impulse",
  "곡선 보간": "Curve interpolation",
  "모터 좌표 방향": "Motor axis direction",
  "기준 기압": "Reference pressure",
  "건조 질량중심 위치": "Dry center of mass position",
  "그레인 개수": "Number of grains",
  "그레인 밀도": "Grain density",
  "그레인 바깥 반경": "Grain outer radius",
  "그레인 초기 안쪽 반경": "Grain initial inner radius",
  "그레인 초기 높이": "Grain initial height",
  "그레인 간격": "Grain separation",
  "그레인 질량중심 위치": "Grain center of mass position",
  "목 반경": "Throat radius",
  "반경 방향으로만 연소": "Radial burn only",
  "연소실 반경": "Chamber radius",
  "연소실 높이": "Chamber height",
  "연소실 위치": "Chamber position",
  "초기 추진제 질량": "Initial propellant mass",
  "모터 장착 위치": "Motor mounting position",
  "비추진 항력 계수": "Power-off drag coefficient",
  "추진 중 항력 계수": "Power-on drag coefficient",
  "레일 버튼": "Rail buttons",
  "위쪽 버튼 위치": "Upper button position",
  "아래쪽 버튼 위치": "Lower button position",
  "버튼 각도": "Button angle",
  "탱크 양 끝 구면 캡": "Spherical tank end caps",
  "유량 시간 범위": "Flow time range",
  액체: "Liquid",
  가스: "Gas",
  "액체 질량": "Liquid mass",
  "가스 질량": "Gas mass",
  "기체 질량": "Airframe mass",
  "탱크 계산 분할 수": "Tank discretization points",
  "중력 가속도 직접 지정": "Custom gravity",
  "대기 계산 상한 고도": "Atmosphere altitude limit",
  기압: "Pressure",
  기온: "Temperature",
  "동쪽 바람 u": "East wind u",
  "북쪽 바람 v": "North wind v",
  "자료 파일 · 제공자": "Data file · provider",
  "자료 변수 매핑": "Data variable mapping",
  "기압 단위 · 환산 계수": "Pressure unit · conversion factor",
  "앙상블 멤버 번호": "Ensemble member",

  // lib/geography.ts
  "지도 좌표 변환 범위는 발사점에서 10 km입니다.":
    "The map coordinate conversion covers 10 km from the launch point.",
  "궤적 자료에 {0} 열이 없습니다.": "The trajectory has no {0} column.",
  "궤적의 시간·위치·고도 자료가 올바르지 않습니다.":
    "The trajectory's time, position or altitude data is invalid.",

  // lib/geometry.ts
  "기체 원점 → 노즈 방향이 +z": "Body origin → nose is +z",
  "기체 원점 → 모터 장착 원점": "Body origin → motor mounting origin",
  "기체 원점 기준의 축 방향 위치": "Axial position from the body origin",
  "기체 원점 → 낙하산 부착점": "Body origin → parachute attachment",
  "핀 루트 앞전 → 루트 뒷전": "Fin root leading edge → root trailing edge",
  "핀 끝단 앞전 → 끝단 뒷전": "Fin tip leading edge → tip trailing edge",
  "장착 기체 표면 → 핀 끝단의 반경 방향 거리":
    "Radial distance from the body surface to the fin tip",
  "핀 루트 앞전 기준의 끝단 앞전 후퇴 거리":
    "Tip leading edge setback from the root leading edge",
  "기체 중심축 → 핀 장착 표면": "Body axis → fin mounting surface",
  "핀 판의 양쪽 면 사이 두께": "Thickness between the two faces of the fin",
  "첫 번째 핀 기준 · {0}": "First fin · {0}",
  "부품 중심 기준으로 앞뒤에 길이의 절반씩":
    "Half the length on each side of the part center",
  "입력 명목 길이 · 둔화된 실제 형상 길이와 다를 수 있음":
    "Nominal input length · may differ from the actual blunted length",
  "기체 중심축 → 기준 기체 반경": "Body axis → reference body radius",
  "중심축 → 바깥 표면 · +r 방향": "Axis → outer surface · +r direction",
  "안쪽 표면 → 바깥 표면 · 반경 방향 벽 두께":
    "Inner → outer surface · radial wall thickness",

  // lib/materials.ts
  체적밀도: "Bulk density",
  면밀도: "Areal density",
  선밀도: "Linear density",

  // lib/panels.ts
  프로젝트: "Project",
  속성: "Properties",
  "로켓 설계": "Rocket design",
  "발사 환경": "Launch environment",
  "지형 · 궤적": "Terrain · Trajectory",
  "작업 · 문제": "Jobs · Problems",
  "비행 결과": "Flight results",

  // lib/parts.ts
  동체: "Body tube",
  "기체 원점 → 동체 뒤끝": "Body origin → aft end of the tube",
  "동체 뒤끝 → 앞끝 · +z 방향": "Aft → fore end of the tube · +z direction",
  노즈: "Nose cone",
  "기체 원점 → 노즈 끝": "Body origin → nose tip",
  "노즈 끝 → 밑면 · −z 방향": "Nose tip → base · −z direction",
  "사다리꼴 핀": "Trapezoidal fins",
  "기체 원점 → 핀 루트 앞전": "Body origin → fin root leading edge",
  "타원형 핀": "Elliptical fins",
  테일: "Transition",
  "기체 원점 → 테일 앞끝": "Body origin → fore end of the transition",
  "테일 앞끝 → 뒤끝 · −z 방향":
    "Fore → aft end of the transition · −z direction",
  "기체 원점 → 부품 중심": "Body origin → part center",
  "줄 · 웨빙": "Line · webbing",
  낙하산: "Parachute",
  "CAD 부품": "CAD part",
  "이 부품은 파일로만 추가합니다: {0}":
    "This part can only be added from a file: {0}",

  // lib/runStatus.ts
  " (외 {0}건)": " (+{0} more)",
  "설계 입력을 확인하세요.": "Check the design input.",
  "계산용 지형을 가져오는 중": "Fetching terrain for the simulation",
  "기상 자료를 갱신하는 중": "Updating weather data",
  "미리보기 계산 중": "Computing the preview",
  "실행 준비됨": "Ready to run",

  // lib/stability.ts
  안정: "Stable",
  "여유 부족": "Low margin",
  불안정: "Unstable",
  "계산 불가": "Not available",
  "안정 여유를 계산하지 못했습니다. {0}":
    "Could not compute the stability margin. {0}",
  "안정 여유를 계산할 수 없습니다. 노즈·핀 같은 공력면을 확인하세요.":
    "The stability margin is undefined. Check the aerodynamic surfaces, such as the nose and fins.",
  "불안정한 기체입니다. 압력중심이 무게중심보다 앞에 있습니다 (최소 여유 {0} cal).":
    "Unstable airframe: the center of pressure is ahead of the center of gravity (minimum margin {0} cal).",
  "안정 여유가 1 cal보다 작습니다 (최소 {0} cal).":
    "The stability margin is below 1 cal (minimum {0} cal).",

  // lib/telemetry.ts
  "시간 (s)": "Time (s)",
  "동쪽 위치 (m)": "East position (m)",
  "북쪽 위치 (m)": "North position (m)",
  "고도 (m ASL)": "Altitude (m ASL)",
  "동쪽 속도 (m/s)": "East velocity (m/s)",
  "북쪽 속도 (m/s)": "North velocity (m/s)",
  "수직 속도 (m/s)": "Vertical velocity (m/s)",
  "쿼터니언 e0": "Quaternion e0",
  "쿼터니언 e1": "Quaternion e1",
  "쿼터니언 e2": "Quaternion e2",
  "쿼터니언 e3": "Quaternion e3",
  "각속도 ω1 (rad/s)": "Angular rate ω1 (rad/s)",
  "각속도 ω2 (rad/s)": "Angular rate ω2 (rad/s)",
  "각속도 ω3 (rad/s)": "Angular rate ω3 (rad/s)",
  대기: "Queued",
  "실행 중": "Running",
  "취소 중": "Cancelling",
  완료: "Done",
  실패: "Failed",
  취소: "Cancel",
  취소됨: "Cancelled",
  "시간 초과": "Timed out",
  중단: "Interrupted",

  // lib/templates.ts
  "일반 모터": "Generic motor",
  "고체 모터": "Solid motor",
  "액체 모터": "Liquid motor",
  "하이브리드 모터": "Hybrid motor",
  "사용자 탱크": "Custom tank",
  "사용자 액체": "Custom liquid",
  "사용자 기체": "Custom gas",

  // lib/terrain.ts
  "미지정 · 검증 불가": "Not set · cannot verify",
  "EGM96 정표고": "EGM96 orthometric height",
  "EGM2008 정표고": "EGM2008 orthometric height",
  "국가 수직 기준 · 원본 자료 기준":
    "National vertical datum · as in the source",
  "타원체고 h": "Ellipsoidal height h",
  "발사 위치의 좌표 기준을 WGS84로 지정하세요.":
    "Set the launch position's datum to WGS84.",
  "발사 고도를 자동 설정하려면 계산용 지형을 가져와야 합니다.":
    "Fetch terrain for the simulation to set the launch elevation automatically.",
  "지형의 수직 고도 기준을 확인한 뒤 다시 가져오세요.":
    "Confirm the terrain's vertical datum, then fetch it again.",
  "발사점의 지형 고도와 발사대 높이를 확인하세요. 범위 밖·결측 고도는 사용할 수 없습니다.":
    "Check the terrain elevation at the launch point and the pad height. Out-of-range or missing elevations cannot be used.",
  "지형과 발사대 높이에 맞춰 발사 고도를 갱신하고 있습니다.":
    "Updating the launch elevation to the terrain and pad height.",

  // lib/weather.ts
  "University of Wyoming · 고층 관측":
    "University of Wyoming · upper-air sounding",
  "CSV · Excel 파일": "CSV · Excel file",
  "기상 조회에는 WGS84 좌표가 필요합니다.":
    "Weather requests need WGS84 coordinates.",
  "발사 날짜와 시각을 먼저 지정하세요.": "Set the launch date and time first.",
  "요청 뒤 발사장·고도·시각이 바뀌었습니다. 기상을 다시 가져오세요.":
    "The site, elevation or time changed after the request. Fetch the weather again.",
  "자료 고도 범위에 발사 고도가 포함되지 않습니다. 다른 자료를 사용하세요.":
    "The launch elevation is outside the data's altitude range. Use other data.",

  // features/environment/awsTerrain.ts
  "AWS 지형 타일 크기가 올바르지 않습니다.":
    "The AWS terrain tile has the wrong size.",
  "AWS 지형 타일에 결측 값이 있습니다.":
    "The AWS terrain tile has missing values.",
  "AWS 지형 타일에 유효하지 않은 고도가 있습니다.":
    "The AWS terrain tile has an invalid elevation.",
  "AWS 지형 타일 요청에 실패했습니다.": "The AWS terrain tile request failed.",
  "AWS 지형 타일 크기 제한을 초과했습니다.":
    "The AWS terrain tile exceeds the size limit.",
  "AWS 지형 타일을 읽을 수 없습니다.": "Could not read the AWS terrain tile.",
  "고도 이미지 읽기를 시작할 수 없습니다.":
    "Could not start reading the elevation image.",
  "결측 고도가 있어 저장된 3D 계산 지형을 표시할 수 없습니다.":
    "The saved terrain has missing elevations, so it cannot be shown in 3D.",
  'Terrain Tiles · USGS and contributors · <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">출처·이용 조건</a>':
    'Terrain Tiles · USGS and contributors · <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Sources and terms</a>',

  // features/environment/cesiumScene.ts
  "VWorld API 키를 입력하고 연결을 누르세요. 고도 자료는 유지됩니다.":
    "Enter a VWorld API key and press Connect. Elevation data is kept.",
  '<a href="https://www.vworld.kr/">공간정보 오픈플랫폼 VWorld</a>':
    '<a href="https://www.vworld.kr/">VWorld geospatial platform</a>',
  "VWorld 배경 요청 실패. API 키·WMTS 권한·등록 서비스 주소를 확인하세요. 고도 자료는 유지됩니다.":
    "The VWorld imagery request failed. Check the API key, WMTS permission and registered service address. Elevation data is kept.",
  "배경 지도 연결 실패. 고도 자료·좌표·궤적은 별도로 표시됩니다.":
    "Could not connect to the base map. Elevation data, coordinates and trajectories are still shown.",
  "실행 발사점": "Run launch point",
  발사점: "Launch point",
  "예측 착륙": "Predicted landing",

  // features/environment/Environment.tsx
  "발사장 · 환경": "Launch site · Environment",
  "발사 환경 설정": "Launch environment settings",
  "위치 · 지형": "Location · Terrain",
  "시각 · 기상": "Time · Weather",
  "발사 위치": "Launch position",
  위도: "Latitude",
  경도: "Longitude",
  "좌표 기준": "Datum",
  "좌표 기준 선택은 변환이 아닙니다. 입력 좌표에 맞게 지정하세요.":
    "Choosing a datum does not convert coordinates. Match it to the ones you entered.",
  "발사 고도 설정": "Launch elevation mode",
  "지형 + 발사대 · 자동": "Terrain + pad · automatic",
  "수동 입력 · 측량 고도": "Manual · surveyed elevation",
  "발사 고도": "Launch elevation",
  "수직 고도 기준": "Vertical datum",
  "발사대 높이": "Pad height",
  "구조물·기단 위에서 발사하면 그 높이도 발사대 높이에 더하세요. 지도 고도에 이미 포함된 높이는 중복해서 더하지 마세요.":
    "When launching from a structure or platform, add its height to the pad height. Do not add height the map elevation already includes.",
  "발사 고도와 기준을 지형 + 발사대 높이에 자동으로 맞춥니다.":
    "Launch elevation and datum follow the terrain plus pad height automatically.",
  "변경된 발사 위치·고도·시각의 기상을 자동으로 갱신하고 있습니다…":
    "Updating the weather for the changed launch position, elevation or time…",
  "고도 경고 허용차": "Elevation warning tolerance",
  "지오이드 기복 N 직접 지정": "Set geoid undulation N",
  "지오이드 기복 N": "Geoid undulation N",
  "h = H + N. 다른 수직 기준을 비교할 때 해당 장소의 N이 필요합니다.":
    "h = H + N. Comparing different vertical datums requires N at that location.",
  "고도 비교 통과": "Elevation check passed",
  "고도 차이 경고": "Elevation mismatch",
  "고도 미검증": "Elevation not verified",
  "지표면 {0} m · 차이 {1} m": "Ground {0} m · difference {1} m",
  "지면 모델": "Ground model",
  "발사 고도 평면": "Flat at launch elevation",
  "지형 충돌 · RocketPy 1.13 전용": "Terrain impact · RocketPy 1.13 only",
  "대기 계산 범위 · 중력": "Atmosphere range · Gravity",
  "중력을 자동으로 두면 위도·고도에 따른 모델을 사용합니다. 대기 계산 상한은 발사 고도보다 높게 지정하세요.":
    "Automatic gravity uses a model based on latitude and altitude. Set the atmosphere altitude limit above the launch elevation.",
  "발사장 {0}°, {1}° · {2} m": "Launch site {0}°, {1}° · {2} m",

  // features/environment/mapTerrain.ts
  "결측 고도가 있어 3D 지형을 만들 수 없습니다. 위치·조회 반경을 바꿔 다시 가져오세요.":
    "Missing elevations prevent a 3D terrain. Change the position or radius and fetch it again.",

  // features/environment/SiteSearch.tsx
  "발사장 선택": "Choose launch site",
  "{0}개 장소 · 사용할 위치를 선택하세요.":
    "{0} places · choose the one to use.",
  "검색 결과가 없습니다. 시·군·구를 함께 입력하거나 지도에서 선택하세요.":
    "No results. Add the city or district, or choose a point on the map.",
  "장소명 검색": "Search by place name",
  "예: 울산, UNIST, 유니스트길 50": "e.g. Ulsan, UNIST, UNIST-gil 50",
  "검색 범위": "Search area",
  대한민국: "South Korea",
  "전 세계": "Worldwide",
  "검색 중…": "Searching…",
  "장소 검색": "Search places",
  "한국어·영문 장소명과 도로명 주소를 검색합니다. 검색 위치는 장소의 대표점이므로 정확한 발사점은 지도에서 선택하세요.":
    "Searches Korean and English place names and street addresses. A result marks a representative point, so choose the exact launch point on the map.",
  "· 도시 검색 보완: Open-Meteo / GeoNames":
    "· Additional city search: Open-Meteo / GeoNames",
  "{0} 위치를 적용했습니다. 고도 설정과 시간대를 확인하세요.":
    "Applied the location {0}. Check the elevation mode and time zone.",
  "시간대 확인 필요": "check the time zone",
  "지도 선택 취소": "Cancel map selection",
  "지도에서 발사점 선택": "Choose launch point on map",
  "위치 선택은 WGS84로 적용합니다. 자동 모드는 새 지형을 가져온 뒤 발사 고도를 맞추고, 수동 모드는 입력 고도를 유지합니다.":
    "The position is applied in WGS84. Automatic mode fetches new terrain and then matches the launch elevation; manual mode keeps the elevation you entered.",

  // features/environment/TerrainMap.tsx
  "표시 자료": "Displayed data",
  "편집 중인 발사장": "Launch site being edited",
  "선택 실행 결과": "Selected run",
  "지도 보기": "Map view",
  "발사장 맞춤": "Fit launch site",
  "전체 궤적": "Whole trajectory",
  "고도 격자": "Elevation grid",
  "선택 취소 · Esc": "Cancel selection · Esc",
  "발사점 선택": "Choose launch point",
  "배경 지도": "Base map",
  없음: "None",
  "VWorld · 위성영상 · API 키": "VWorld · satellite imagery · API key",
  "VWorld API 키": "VWorld API key",
  연결: "Connect",
  "키 발급 사이트": "Get a key",
  "키는 현재 앱 메모리에서만 사용합니다. VWorld에서 등록한 서비스 URL·허용 도메인과 이 앱의 실행 주소가 맞아야 합니다.":
    "The key stays in this app's memory only. The service URL or allowed domain registered with VWorld must match this app's address.",
  "지표면을 클릭하면 발사점으로 지정합니다. 발사 고도는 유지됩니다. 취소: Esc.":
    "Click the ground to set the launch point. The launch elevation is kept. Cancel: Esc.",
  "지도 다시 시작": "Restart map",
  "실행 {0} · {1}{2}": "Run {0} · {1}{2}",
  "상태 확인 중": "checking status",
  " · 궤적 불러오는 중…": " · loading trajectory…",
  "실행 이력에서 결과를 선택하세요.": "Choose a result in the run history.",
  "AWS/선택한 소스의 계산용 고도를 가져오는 중…":
    "Fetching simulation elevations from AWS or the selected source…",
  "발사장 지형과 비행 궤적": "Launch site terrain and flight trajectory",
  "지도 정보 · 도움말{0}{1}": "Map information · Help{0}{1}",
  " · 일부 낮은 해상도 지형": " · some low-resolution terrain",
  " · 고도 기준 미확인": " · vertical datum not confirmed",
  "실행 {0} · {1} 궤적 · 선택 시간 {2} s · 당시 발사 환경·고도 자료 사용{3}":
    "Run {0} · {1} trajectory · selected time {2} s · uses the environment and elevations of that run{3}",
  " · 간추린 궤적": " · simplified trajectory",
  "3D 지형 사용 불가 · 타원체 표면 표시":
    "3D terrain unavailable · showing the ellipsoid",
  "{0}{1} · 고도 {2} · 표본 간격 {3} m · {4}":
    "{0}{1} · elevation {2} · sample spacing {3} m · {4}",
  "3D 지형 · 높이 배율 1× · ": "3D terrain · height scale 1× · ",
  "경계 밖 AWS 참고 지형": "AWS reference terrain outside the area",
  "격자 밖 기준 타원체": "reference ellipsoid outside the grid",
  "AWS 주변 지형 · 계산용 고도 영역 없음":
    "AWS surrounding terrain · no simulation elevations",
  "고도 자료 없음 · 타원체 표면 표시":
    "No elevation data · showing the ellipsoid",
  " · 고도 기준/N 미확인: 3D 절대 높이는 근사 표시":
    " · datum/N not confirmed: absolute 3D heights are approximate",
  "AWS 실제 고도 · 높이 배율 1×. 경계 안은 저장된 계산용 고도, 경계 밖은 주변 지형 표시입니다. 사진처럼 보이는 표면은 VWorld 위성영상을 추가하세요.":
    "Actual AWS elevations · height scale 1×. Inside the boundary are the saved simulation elevations; outside is surrounding terrain for display. Add VWorld satellite imagery for a photographic surface.",
  "일부 AWS 주변 지형은 정상적인 낮은 해상도 자료로 표시합니다. 저장된 계산용 고도는 유지됩니다.":
    "Some surrounding AWS terrain uses valid low-resolution data. The saved simulation elevations are unchanged.",
  "배경 지도 꺼짐 · 도로·지명은 OpenStreetMap, 위성영상은 VWorld를 선택하세요.":
    "Base map off · choose OpenStreetMap for roads and place names, or VWorld for satellite imagery.",
  "고도 자료가 없어 산·계곡이 표시되지 않습니다. 발사 환경 → 위치·지형에서 고도 자료를 가져오세요. 온라인 배경 지도에는 지형 높이가 포함되지 않습니다.":
    "Without elevation data, mountains and valleys are not shown. Fetch elevations under Launch environment → Location · Terrain. Online base maps do not include terrain height.",
  "드래그로 이동하고 휠로 확대·축소합니다. 3D에서는 Ctrl을 누른 채 드래그하거나 마우스 가운데 버튼으로 드래그해 시점을 조절합니다.":
    "Drag to pan and scroll to zoom. In 3D, hold Ctrl while dragging or drag with the middle mouse button to rotate or tilt the view.",
  "‘전체 궤적’을 누르면 비행 경로가 한 화면에 들어옵니다. 3D에서는 경로를 옆에서 볼 수 있습니다.":
    "Select Whole trajectory to fit the entire flight on screen. In 3D, this shows the flight from the side.",
  "‘발사장 맞춤’을 누르면 발사장 주변이 보입니다.":
    "Select Fit launch site to see the surrounding area.",
  "예측 착륙 {0}°, {1}° · {2}": "Predicted landing {0}°, {1}° · {2}",

  // features/environment/TerrainSources.tsx
  "지형 자료": "Terrain data",
  "고도 자료 소스": "Elevation source",
  "AWS Open Data · Terrain Tiles · 기본":
    "AWS Open Data · Terrain Tiles · default",
  "국토정보플랫폼 · 로컬 DEM 원본":
    "Korean National Geographic Information Platform · local DEM",
  "OpenTopography · API 키": "OpenTopography · API key",
  "Open Topo Data · 기존 SRTM90m": "Open Topo Data · legacy SRTM90m",
  "지형 조회 반경": "Terrain radius",
  "목표 표본 간격": "Target sample spacing",
  "발사장 위치가 정해지면 AWS 고도를 자동으로 가져옵니다. AWS 계정·키는 필요하지 않습니다. 다른 자료는 소스를 변경해 가져오세요.":
    "AWS elevations are fetched automatically once the launch site is set. No AWS account or key is needed. Change the source to fetch other data.",
  "국토정보플랫폼 다운로드 사이트 열기":
    "Open the National Geographic Information Platform download site",
  "내려받은 IMG·GeoTIFF·ASC·HGT에서 현재 발사장 주변을 읽습니다. 파일에 좌표계가 없을 때만 EPSG를 직접 지정하세요.":
    "Reads the area around the launch site from a downloaded IMG, GeoTIFF, ASC or HGT file. Set the EPSG code only when the file has no coordinate system.",
  "원본 고도 기준": "Source vertical datum",
  "원본 좌표계 EPSG 직접 지정": "Set the source EPSG code",
  "원본 EPSG 코드": "Source EPSG code",
  "자료 설명서 확인": "see the data documentation",
  "원본 고도 단위": "Source elevation unit",
  "API 키 발급 사이트 다시 열기": "Open the API key site again",
  "portal.opentopography.org → My Account에서 발급합니다. 키는 설정·설계·실행 파일에 저장하지 않습니다.":
    "Get a key at portal.opentopography.org → My Account. The key is not stored in settings, designs or run files.",
  "OpenTopography API 키": "OpenTopography API key",
  "고도 데이터셋": "Elevation dataset",
  "고도 자료 가져오는 중…": "Fetching elevation data…",
  "AWS 지형 새로고침": "Refresh AWS terrain",
  "DEM 파일 선택하여 가져오기": "Choose and import a DEM file",
  "주변 {0} km 고도 자료 가져오기": "Fetch elevations within {0} km",
  "최대 257×257 표본으로 보존합니다. 지도와 지형 충돌 계산은 같은 고도를 사용합니다. 온라인 조회는 현재 좌표를 서비스에 전송합니다.":
    "Keeps at most 257×257 samples. The map and terrain impact use the same elevations. Online requests send the current coordinates to the service.",
  "{0} · {1}×{2} · 실제 표본 간격 {3} m · {4}":
    "{0} · {1}×{2} · actual sample spacing {3} m · {4}",
  "발사 고도·기준을 지형 + 발사대로 맞추기":
    "Match launch elevation and datum to terrain + pad",
  "지형을 가져오면 발사 고도를 지면에 맞출 수 있습니다.":
    "Fetch terrain to match the launch elevation to the ground.",
  "원본 고도 기준이 미지정입니다. 자료 설명서에서 확인한 뒤 다시 가져와야 지형 충돌 계산에 사용할 수 있습니다.":
    "The source vertical datum is not set. Confirm it in the data documentation and import again to use terrain impact.",
  "VWorld 위성영상은 지도 상단의 배경 소스에서 선택합니다. 위성영상은 고도 자료와 별개입니다.":
    "Choose VWorld satellite imagery as the base map above the map. Imagery is separate from elevation data.",

  // features/environment/useCesiumMap.ts
  "지도를 시작할 수 없습니다: {0}. 환경 패널의 좌표 입력은 계속 사용할 수 있습니다.":
    "Could not start the map: {0}. You can still enter coordinates in the environment panel.",
  "지도 렌더링 실패: {0}": "Map rendering failed: {0}",
  "AWS 주변 지형 표시 실패: {0}. 저장된 고도 영역은 유지되며, 가져오지 못한 영역은 기준 타원체로 표시됩니다.":
    "Could not show the surrounding AWS terrain: {0}. Saved elevations are kept, and missing areas show the reference ellipsoid.",
  "지표면을 선택하세요. 환경 패널에서 위도·경도를 직접 입력할 수도 있습니다.":
    "Select a point on the ground. You can also enter latitude and longitude in the environment panel.",

  // features/environment/Weather.tsx
  "발사 시각과 기상": "Launch time and weather",
  "발사 시각": "Launch time",
  "날짜 · 현지 시각": "Date · local time",
  "시간대 (IANA)": "Time zone (IANA)",
  "Asia/Seoul 또는 UTC": "Asia/Seoul or UTC",
  "적용 대기": "Active atmosphere",
  "대기 모델": "Atmosphere model",
  "표준 대기 · 무풍": "Standard atmosphere · no wind",
  "사용자 대기 · 바람": "Custom atmosphere · wind",
  "저장된 기상 · {0}": "Saved weather · {0}",
  "RocketPy 직접 자료 · 예보": "RocketPy direct data · forecast",
  "RocketPy 직접 자료 · 재분석": "RocketPy direct data · reanalysis",
  "RocketPy 직접 자료 · 앙상블": "RocketPy direct data · ensemble",
  "RocketPy 직접 자료 · Windy": "RocketPy direct data · Windy",
  "기존 Wyoming 직접 설정": "Legacy direct Wyoming setting",
  "기압·기온을 자동으로 두면 표준 대기를 사용합니다. 표의 첫 열은 고도(m ASL), 둘째 열은 해당 값입니다. 상수는 전 고도에 적용합니다.":
    "Automatic pressure and temperature use the standard atmosphere. The first table column is altitude (m ASL) and the second is the value. A constant applies at every altitude.",
  "온라인 기상 가져오기": "Fetch online weather",
  자료원: "Source",
  "관측소 번호 · WMO 5자리": "Station number · 5-digit WMO",
  "예: 47122": "e.g. 47122",
  "관측 시각 · UTC": "Observation time · UTC",
  "관측소와 UTC 시각을 직접 선택하세요. 00·03·06·09·12·15·18·21시 중 실제 관측이 있는 시각만 조회할 수 있습니다.":
    "Choose the station and UTC time yourself. Only 00, 03, 06, 09, 12, 15, 18 and 21 UTC with an actual sounding can be fetched.",
  "자료를 확인한 뒤 적용하세요. 현재 대기는 아직 유지됩니다.":
    "Review the data before applying it. The current atmosphere is still in use.",
  "조회 중 발사장·고도·시각이 바뀌어 응답을 적용하지 않았습니다.":
    "The site, elevation or time changed during the request, so the response was not applied.",
  "기상 자료 요청 중…": "Requesting weather…",
  "고도별 기상 가져오기": "Fetch weather by altitude",
  "적용된 온라인 기상은 위치·고도·발사 시각을 바꾸면 자동으로 다시 가져와 적용합니다. Wyoming은 선택한 관측소·관측 시각을 유지합니다. 사용자 대기와 CSV·Excel의 고도별 수치는 자동으로 바꾸지 않습니다.":
    "Applied online weather is fetched again automatically when the position, elevation or launch time changes. Wyoming keeps the chosen station and time. Custom atmospheres and CSV or Excel profiles are never changed automatically.",
  "변경된 발사 환경의 기상을 자동으로 갱신하고 있습니다…":
    "Updating the weather for the changed launch environment…",
  "클릭 시 관측소 번호·관측 시각을 University of Wyoming에 전송합니다. 기상관측 풍선의 고층 관측 자료이며, 발사 시각의 예보와 다릅니다. 발사장 위치·고도는 자동으로 바꾸지 않습니다.":
    "Clicking sends the station number and time to the University of Wyoming. This is a weather balloon sounding, not a forecast for the launch time. The launch position and elevation do not change.",
  "클릭 시 좌표·고도·발사 시각을 Open-Meteo에 전송합니다. 최근 5일~향후 9일 범위이며 모델별 제공 기간이 다릅니다.":
    "Clicking sends the coordinates, elevation and launch time to Open-Meteo. It covers the last 5 to the next 9 days; the period varies by model.",
  "적용 전 미리보기": "Preview before applying",
  "적용된 기상": "Applied weather",
  "{0} {1}°, {2}° · {3}개 고도": "{0} {1}°, {2}° · {3} levels",
  관측소: "Station",
  "적용 위치": "Applied position",
  "조회 격자": "Data grid",
  "자료 범위 {0}~{1} m · 비행 좌표 고도":
    "Data range {0}–{1} m · flight altitude",
  "발사 환경이 바뀌어 기상을 자동 갱신하고 있습니다.":
    "The launch environment changed; updating the weather automatically.",
  "발사장·고도·시각이 바뀌었습니다. 기상 자료를 다시 가져오세요.":
    "The site, elevation or time changed. Fetch the weather again.",
  "기상을 적용했습니다. 설계·실행에 이 자료가 보존되며 재실행 시 다시 조회하지 않습니다.":
    "Weather applied. The design and its runs keep this data, and reruns do not fetch it again.",
  "이 기상 적용": "Apply this weather",
  "고도별 수치": "Values by altitude",
  "고도별 기압·기온·동북 방향 풍속":
    "Pressure, temperature, east and north wind by altitude",
  "고도 m": "Altitude m",
  "처음 200개 고도만 표시합니다. 계산에는 전체 {0}개를 사용합니다.":
    "Only the first 200 levels are shown. The simulation uses all {0}.",
  "{0} · 가져온 시각 {1}": "{0} · fetched {1}",
  "예보는 정시 사이의 바람 벡터와 기상값을 시간 보간하며, 지상 기온(2 m)·바람(10 m)을 발사대 지면 고도에 적용합니다. 모든 자료는 고도 사이를 보간하며, 비행이 자료 고도 범위를 벗어나면 결과를 저장하지 않습니다.":
    "Forecast winds and values are interpolated between hours. Surface temperature (2 m) and wind (10 m) apply at the pad's ground elevation. All data is interpolated by altitude; if a flight leaves the data range, its result is not saved.",
  "고도 기준 미지정: 입력 고도를 해수면 기준으로 가정합니다. 지형·기상 적용 전에 고도 기준을 확인하세요.":
    "Vertical datum not set: the elevation is assumed to be above sea level. Confirm the datum before applying terrain or weather.",

  // features/environment/WeatherFile.tsx
  "열과 단위를 확인하세요. 단위는 자동 판별하지 않습니다.":
    "Check the columns and units. Units are not detected automatically.",
  "열 선택": "Choose column",
  "기상 파일 가져오기": "Import weather file",
  "파일 처리 중…": "Processing file…",
  "CSV · Excel (.xlsx) 선택": "Choose CSV · Excel (.xlsx)",
  "첫 행에 열 이름, 다음 행부터 고도·기압·기온·바람 수치를 넣으세요. 최대 8 MiB·4096행입니다. 수식은 값으로 붙여넣고, .xls는 .xlsx로 저장하세요.":
    "Put column names in the first row, then altitude, pressure, temperature and wind values. At most 8 MiB and 4096 rows. Paste formulas as values, and save .xls files as .xlsx.",
  "{0} · {1}행": "{0} · {1} rows",
  "Excel 시트": "Excel sheet",
  "원본 표 미리보기 · 처음 5행": "Source table preview · first 5 rows",
  "선택한 기상 파일의 원본 열과 수치":
    "Columns and values of the selected weather file",
  "고도 열": "Altitude column",
  "고도 단위": "Altitude unit",
  "파일 고도 기준": "File altitude reference",
  "해수면 기준 · 기하 고도": "Above sea level · geometric",
  "발사대 지면 기준 (AGL)": "Above the pad's ground (AGL)",
  "해수면 기준 · 지오포텐셜 고도": "Above sea level · geopotential",
  "기압 열": "Pressure column",
  "기압 단위": "Pressure unit",
  "기온 열": "Temperature column",
  "기온 단위": "Temperature unit",
  "바람 형식": "Wind format",
  "동쪽 u · 북쪽 v 성분": "East u · north v components",
  "풍속 · 풍향 (불어오는 방향, °)": "Speed · direction (from, °)",
  "동쪽 바람 u 열": "East wind u column",
  "북쪽 바람 v 열": "North wind v column",
  "풍속 열": "Wind speed column",
  "풍향 열 · 북풍 0°, 동풍 90°": "Wind direction column · north 0°, east 90°",
  "풍속 단위": "Wind speed unit",
  "파일의 적용 위치·시각은 현재 발사 설정에 연결됩니다. 실제 자료의 관측 위치·시각과 고도 기준을 확인하세요. 자료는 고도순으로 정렬하며, 결측·중복 고도·기압 역전은 오류로 표시합니다.":
    "The file is tied to the current launch position and time. Check the actual observation position, time and altitude reference. Rows are sorted by altitude; missing values, repeated altitudes and pressure inversions are errors.",
  "아래 고도별 미리보기를 확인한 뒤 적용하세요.":
    "Check the preview by altitude below, then apply it.",
  "처리 중 설정이 바뀌었습니다. 미리보기를 다시 만드세요.":
    "Settings changed during processing. Create the preview again.",
  "파일 기상 미리보기 만들기": "Preview weather from file",

  // features/results/FlightFit.tsx
  "비행 기록": "Flight record",
  "이번 설정": "This setup",
  "보정 후": "After the fit",
  "비행 기록과 보정 전후의 상승 고도":
    "Climb in the flight record, before and after the fit",
  "설계에 적용됨": "Applied to the design",
  "이 배율을 설계에 적용": "Apply these factors to the design",
  "고도계 최고 고도": "Altimeter apogee",
  "기록과의 차이": "Difference from the record",
  "상승 시간": "Climb time",
  "항력 × {0} (±{1}%) · 추력 × {2} (±{3}%)":
    "Drag × {0} (±{1}%) · Thrust × {2} (±{3}%)",
  "두 배율은 보정 없는 계산에 곱하는 값입니다. 연소가 끝난 뒤의 상승 구간으로 구합니다. 추력 배율에는 질량과 발사각의 오차도 섞입니다. 상승 시간은 최고 고도의 1%를 지날 때부터 잽니다. 한 번의 비행으로는 모터마다 다른 추력을 알 수 없으므로 몬테카를로 표준편차는 줄이지 마세요.":
    "Both factors multiply the unfitted calculation. They come from the climb after burnout. The thrust factor also absorbs mass and launch angle errors. Climb time starts when the rocket passes 1% of the apogee. One flight cannot show how thrust varies between motors, so do not reduce the Monte Carlo deviations.",

  // features/results/AnalysisResults.tsx
  "최고점 AGL": "Apogee AGL",
  "착륙 동쪽": "Landing east",
  "착륙 북쪽": "Landing north",
  "발사점부터 거리": "Distance from launch",
  "관측된 비행 사건별 분포 (m)": "Distribution of observed flight events (m)",
  항목: "Quantity",
  "표본 수": "Samples",
  평균: "Mean",
  표준편차: "Standard deviation",
  중앙값: "Median",
  "관측값 없음": "No observations",
  "발사점 기준 착륙 위치 {0}개, 동쪽과 북쪽 좌표(m)":
    "{0} landing positions from the launch point, east and north (m)",
  "북쪽 (m)": "North (m)",
  "동쪽 (m)": "East (m)",
  "{0}회 · 동쪽 {1} m · 북쪽 {2} m": "Run {0} · east {1} m · north {2} m",
  "기준 비행은 통계에서 제외합니다. 5%와 95%는 각 항목의 백분위수입니다. 최고점 또는 착륙에 도달하지 않은 비행은 해당 항목에서 제외합니다.":
    "The nominal flight is excluded from the statistics. 5% and 95% are percentiles of each quantity. Flights that do not reach apogee or landing are excluded from that quantity.",
  "몬테카를로 · {0}회": "Monte Carlo · {0} runs",
  "시드 {0}": "Seed {0}",
  "표본별 CSV 내보내기": "Export samples as CSV",
  "기준 비행 센서": "Nominal flight sensors",
  "{0} · {1} Hz · {2}개": "{0} · {1} Hz · {2} samples",
  "센서 CSV 내보내기": "Export sensors as CSV",

  // features/results/Query.tsx
  "조회 구간 · 변수 · 표시 점 수": "Range · variables · points shown",
  "시작 시각 제한": "Limit start time",
  "조회 시작": "Start",
  "종료 시각 제한": "Limit end time",
  "조회 종료": "End",
  "최대 표시 점 수": "Maximum points shown",
  "조회 변수 · 시간은 항상 포함": "Variables · time is always included",
  "{0}행 중 {1}행 표시{2}": "{1} of {0} rows shown{2}",
  " · 축약됨": " · decimated",
  "조회 중…": "Loading…",
  "조회 적용": "Apply range",
  "전체 기본 조회를 표시합니다.": "Showing the full default range.",
  "기본 조회 표시": "Show default range",
  "표시 자료만 제한합니다. 저장된 원본과 CSV 내보내기는 전체 수치를 사용합니다.":
    "Limits the display only. The saved original and CSV export keep every value.",

  // features/results/Results.tsx
  "보고된 입력 오류 없음": "No input errors reported",
  "시뮬레이션 실행 이력": "Simulation run history",
  실행: "Run",
  상태: "Status",
  단계: "Stage",
  "최대 RSS": "Peak RSS",
  작업: "Action",
  "실행하면 이곳에 상태와 이력이 표시됩니다.":
    "Runs and their status appear here.",
  "입력·연결 상태": "Input · connection status",
  " · 결과 불러오는 중…": " · loading result…",
  "하단 실행 이력에서 완료된 실행을 선택하세요.":
    "Choose a finished run in the run history below.",
  "결과는 당시 입력 스냅샷을 사용합니다.":
    "Results use the input snapshot of that run.",
  "비행 결과 · {0}": "Flight results · {0}",
  "CSV 내보내기": "Export CSV",
  "재실행 요청 중…": "Requesting rerun…",
  "동일 입력 재실행": "Rerun with same input",
  "이 설계 불러오기": "Load this design",
  "최고 고도": "Maximum altitude",
  "최대 속도": "Maximum speed",
  "레일 이탈 속도": "Rail exit speed",
  "추력 표준편차": "Thrust standard deviation",
  "발사각 표준편차": "Launch angle standard deviation",
  "낙하산 항력 면적 표준편차": "Parachute drag area standard deviation",
  "낙하산 전개 지연 표준편차": "Parachute delay standard deviation",
  "추력은 연소 시간을 유지한 채 곡선 전체가 커지거나 작아집니다. 발사각 오차는 두 직각 방향의 기울기입니다. 낙하산별 독립 표본을 끄면 항력과 지연 오차를 모든 낙하산에 공통으로 적용합니다. 점화 회로 계산을 켜면 전류 부족으로 인한 미전개도 반영합니다.":
    "Thrust scales without changing burn time. Rail angle varies on two perpendicular axes. With independent sampling off, all canopies share the same drag and delay errors. When ignition analysis is enabled, insufficient current can prevent deployment.",
  "최대 가속도 · 상승 중": "Maximum acceleration · ascent",
  "비행 시간": "Flight time",
  "이 실행은 레일 이탈 속도와 최대 가속도를 저장하기 전 버전의 결과입니다. 동일 입력으로 재실행하면 표시됩니다.":
    "This run was saved by a version without rail exit speed and maximum acceleration. Rerun it with the same input to show them.",
  "레일 이탈 속도는 위쪽 레일 버튼이 레일을 벗어날 때의 지면 기준 속도입니다. 최대 가속도는 기체가 실제로 움직이는 가속도여서 가속도계 값과 중력만큼 다르며, 낙하산이 펴질 때의 충격은 포함하지 않습니다.":
    "Rail exit speed is the ground speed when the upper rail button leaves the rail. Maximum acceleration is the airframe's actual motion, so it differs from an accelerometer reading by gravity. It excludes the shock of the parachute opening.",
  "그래프 변수": "Plotted variable",
  "선택한 구간에 자료가 없습니다. 조회 범위를 변경하세요.":
    "No data in the selected range. Change the range.",
  "{0} 시계열": "{0} over time",
  "일시 정지": "Pause",
  재생: "Play",
  "선택 시간": "Selected time",
  "예측 착륙 · {0} · {1}°, {2}°": "Predicted landing · {0} · {1}°, {2}°",
  "지형 충돌": "terrain impact",
  "기상 자료보다 최대 {0} m 낮은 곳까지 내려갔습니다. 그 구간의 기온과 바람은 자료의 가장 낮은 고도 값을 그대로 썼으므로 착륙 위치 오차가 더 클 수 있습니다.":
    "The flight went up to {0} m below the weather data. Temperature and wind there were kept at the lowest level's values, so the landing position can be less accurate.",
  "착륙 위치 없음 · 종료 사유: {0}": "No landing position · ended by: {0}",
  "AGL은 발사 고도 기준. 위치는 예측값이며 바람·모델·지형 해상도 오차가 포함됩니다.":
    "AGL is measured from the launch elevation. Positions are predictions and include wind, model and terrain resolution errors.",
  "선택 시간의 수치 / 키보드 접근":
    "Values at the selected time / keyboard access",

  // features/rocket/CadAssembly.tsx
  "CAD 부품 추가 · STEP / STL": "Add CAD part · STEP / STL",
  "브래킷·탑재물 같은 부품의 형상과 질량·관성을 더합니다. 항력에는 반영하지 않습니다. 부품당 삼각형은 최대 20,000개입니다.":
    "Adds the shape, mass and inertia of a part such as a bracket or payload. Drag does not include it. At most 20,000 triangles per part.",
  형식: "Format",
  "STL · 단일 솔리드": "STL · single solid",
  "가져올 범위": "What to import",
  "파일 전체 · 원래 배치 유지": "Whole file · keep original arrangement",
  "솔리드 하나": "One solid",
  "솔리드 번호": "Solid number",
  "STL 단위": "STL unit",
  "체적 밀도 재질 추가": "Add a bulk-density material",
  "1~128 사이의 솔리드 번호를 선택하세요.":
    "Choose a solid number from 1 to 128.",
  "읽는 중…": "Reading…",
  "STEP 파일 선택": "Choose STEP file",
  "STL 파일 선택": "Choose STL file",
  "CAD 부품 조립": "CAD part assembly",
  "{0} · {1} · 솔리드 {2}개 · 삼각형 {3}개":
    "{0} · {1} · {2} solids · {3} triangles",
  "부피 {0} cm³ · 질량 {1} g": "Volume {0} cm³ · mass {1} g",
  "STEP 원본과 삼각형 모델의 부피 차이 {0}%":
    "Volume difference between STEP and mesh {0}%",
  "위치와 축 외 위치는 부피 중심 기준입니다. 솔리드별 재질을 바꾸면 무게중심만 이동하고 형상은 그대로입니다. 3D에서 이동·회전 손잡이를 사용할 수 있습니다. 외부 돌출물의 항력은 전체 로켓 설정에 추가하세요.":
    "Position and off-axis position refer to the volume center. Changing a solid's material moves only the center of mass, not the shape. Use the move and rotate handles in 3D. Add drag of external protrusions in the whole-rocket settings.",
  "솔리드별 재질 · {0}개": "Materials by solid · {0}",
  "솔리드 #{0}": "Solid #{0}",
  "부품 재질 · {0}": "Part material · {0}",
  "{0}축 회전": "Rotation about {0}",
  "노즈 쪽을 향할 파일 축": "File axis pointing to the nose",
  "직접 입력한 각도": "Custom angles",
  "이 부품 기준점": "Reference on this part",
  "정렬 대상": "Align to",
  "대상 기준점": "Reference on target",
  "축 방향으로 정렬": "Align axially",

  // features/rocket/CircuitImport.tsx
  "회로도 연결": "Connect schematic",
  "회로도 교체": "Replace schematic",
  "회로도 가져오기": "Import schematic",
  "KiCad 회로도·넷리스트, TEL, 핀맵 CSV를 읽습니다. 모델이 하나로 확인된 센서는 현재 로켓에 적용하고, 통신 설정은 PC 검증에 사용합니다.":
    "Reads KiCad schematics and netlists, TEL files and pin map CSVs. Sensors with one confirmed model are applied to this rocket; radio settings are used for PC verification.",
  "{0} · 인식 장치 {1}개{2}": "{0} · {1} recognized devices{2}",
  " · 연결망 {0}개": " · {0} nets",
  "PC 검증용 {0} 통신 방식": "{0} link for PC verification",
  "직접 추가": "added by hand",
  "{0} 삭제": "Delete {0}",
  "모듈 모두 삭제": "Delete all modules",
  "추가할 모듈": "Module to add",
  "모듈 추가": "Add module",
  무선: "Radio",
  전원: "Power",
  기타: "Other",
  "기압계와 IMU는 비행 설정의 센서 설정에서 고릅니다.":
    "Choose the barometer and IMU in the sensor settings of the flight setup.",
  "사용 안 함": "Not used",
  "센서 설정에서 모델과 장착 위치를 조정할 수 있습니다. 보드 핀과 로켓 질량은 그대로 유지됩니다.":
    "Adjust models and mounting positions in the sensor settings. Board pins and the rocket's mass stay the same.",
  "회로 연결 해제 · 센서 설정 유지":
    "Disconnect circuit · keep sensor settings",

  // features/rocket/DesignTables.tsx
  "부품 추가 항력 · SU2": "Added part drag · SU2",
  "같은 조건의 기본 형상과 부품 장착 형상을 비교한 CSV를 선택하세요. 이미 전체 항력에 포함한 부품은 제외하세요.":
    "Choose a CSV comparing the base shape with and without the part at the same conditions. Leave out parts the total drag already includes.",
  "입력 형식과 범위": "Format and range",
  "mach, cd_base, cd_modified, reference_area_m2 네 열이 필요합니다. 각 부품은 고정된 형상을 가정합니다. 첫 Mach 미만은 첫 값을 유지하며 마지막 Mach를 넘으면 계산을 중단합니다.":
    "Four columns are required: mach, cd_base, cd_modified and reference_area_m2. Each part is assumed fixed in shape. Below the first Mach number the first value is held; above the last, the simulation stops.",
  "해석 면적 {0} m²": "Analysis area {0} m²",
  "적용 구간": "Applies",
  "연소 중·연소 후": "During and after burn",
  "연소 후만": "After burn only",
  "추가 항력표 · {0}개 지점": "Added drag table · {0} points",
  "해석 ΔCd": "Analysis ΔCd",
  "기체 ΔCd": "Airframe ΔCd",
  "항력표 제거": "Remove drag table",
  "이미 적용한 항력표입니다.": "This drag table is already applied.",
  "추가 항력 CSV 가져오기": "Import added drag CSV",
  "동쪽 성분 (m/s)": "East component (m/s)",
  "북쪽 성분 (m/s)": "North component (m/s)",
  "기체 질량 (%)": "Airframe mass (%)",
  "항력 (%)": "Drag (%)",
  "반복 측정값 비교": "Compare repeated measurements",
  "같은 조건에서 측정한 풍속과 모터 제외 질량, Cd의 표본 표준편차를 구합니다. 질량과 Cd는 평균 대비 백분율입니다.":
    "Computes sample standard deviations of wind, mass without motor and Cd measured at the same conditions. Mass and Cd are percentages of their means.",
  "측정 CSV 열 보기": "Show CSV columns",
  "wind_east_m_s, wind_north_m_s, airframe_mass_kg, cd 열에 2개 이상의 관측값을 넣으세요.":
    "Give at least 2 observations in the columns wind_east_m_s, wind_north_m_s, airframe_mass_kg and cd.",
  "측정 CSV 비교": "Compare measurement CSV",
  "{0} · {1}개 관측": "{0} · {1} observations",
  설정: "Setting",
  측정: "Measured",
  "측정 편차 적용": "Apply measured deviations",
  "비교 취소": "Cancel comparison",
  "출처 제거 · 수치 유지": "Remove source · keep values",

  // features/rocket/DragEditor.tsx
  "받음각 항력 보정": "Angle-of-attack drag",
  "자동 · {0}": "Automatic · {0}",
  "직접 입력 시 꺼짐": "off for direct input",
  "이 모델에 적용": "applies to this model",
  "적용 · Niskanen 근사": "On · Niskanen approximation",
  "끄기 · 기존 계산": "Off · original calculation",
  "발사대 위와 이탈 후 상대풍으로 받음각을 구해 축 방향 항력을 보정합니다. 0°에서는 그대로이고 17°에서 최대 30% 증가합니다. 큰 받음각과 고속에서는 오차가 클 수 있습니다.":
    "Corrects axial drag for the angle of attack from the relative wind, on the rail and after departure. There is no change at 0° and at most a 30% increase at 17°. Errors can be large at high angles and speeds.",
  "기본 항력에 받음각 보정을 적용하지 않습니다.":
    "No angle-of-attack correction is applied to the base drag.",
  " 직접 입력한 항력이 0° 기준일 때만 보정을 켜세요. 각도별 표에서 보정을 켜면 0° 값만 사용합니다.":
    " Turn the correction on only if your drag input is for 0°. With a table by angle, only the 0° value is used.",
  " 부품 추가 항력은 별도로 더합니다.":
    " Added part drag is summed separately.",
  "기체 항력 · SU2": "Airframe drag · SU2",
  "새 해석은 프로젝트의 전체 로켓 STEP 가져오기에서 실행합니다. 해제하면 기존 수동 항력 곡선을 사용합니다.":
    "Start a new analysis from Import whole rocket STEP in the project panel. Removing this uses the previous manual drag curves.",
  "SU2 항력 해제": "Remove SU2 drag",
  "기체 항력": "Airframe drag",
  "항력 계산 방식": "Drag method",
  "형상 기반 Cd₀ · Mach 0–0.7": "Geometry-based Cd₀ · Mach 0–0.7",
  "발사 안내 부품": "Launch guide",
  "없음 또는 모름": "None or unknown",
  "발사 러그 (봉 안내관)": "Launch lug (rod tube)",
  개수: "Count",
  바깥지름: "Outer diameter",
  "동체 표면에서 튀어나온 높이": "Height above the body surface",
  "핀·동체 간섭": "Fin–body interference",
  "Mach 0–0.7의 영 받음각 축방향 항력 추정입니다. 마찰·기저 항력에 핀 앞뒤 가장자리, 핀과 동체의 간섭, 발사 안내 부품의 항력을 더합니다. 핀 단면은 핀 부품에서 고르세요. 공개된 비행시험과의 오차는 항력계수로 대략 −15~+25%였습니다.":
    "Zero-incidence axial drag estimate for Mach 0–0.7. It adds fin edges, fin–body interference and launch guides to friction and base drag. Choose the fin section on the fin component. Against published flight tests, the drag coefficient was off by about −15 to +25%.",
  "핀 뿌리 필렛, 그 밖의 돌출물과 박리 항력은 포함하지 않습니다. 지원 범위를 넘는 형상·속도는 오류로 중단됩니다.":
    "Fin root fillets, other protrusions and separation drag are not included. Shapes or speeds outside the supported range stop with an error.",
  "부품 표면의 등가 모래 거칠기 ks를 반영합니다. 미지정 표면은 일반 도장면(20 µm)으로 가정하며 Ra는 자동 변환하지 않습니다. 실제 비행에서는 설정한 위치·기상의 레이놀즈수를 매 시간 적용합니다.":
    "Uses the equivalent sand-grain roughness ks of each surface. Surfaces without a value are assumed to have production paint (20 µm); Ra is not converted. In flight, the Reynolds number follows the configured site and weather at every step.",
  "직접 입력 · 측정 곡선": "Direct input · measured curves",
  "형상 기반 Cd₀ · Mach 0–3 예비 추정":
    "Geometry-based Cd₀ · preliminary, Mach 0–3",
  "형상 기반 Cd₀ · 기존 아음속 모델":
    "Geometry-based Cd₀ · legacy subsonic model",
  "Mach 0–3의 영 받음각 축방향 항력 추정입니다. 원뿔형 노즈 (길이/직경 3–10), 동일 직경의 연속 동체, 사다리꼴 핀 3·4개를 지원합니다. 핀은 양 끝이 뾰족한 대칭 쐐기 단면을 가정하며, 두께/시위는 전체 폭에서 5% 이하, 중간 시위선 후퇴각은 ±10° 이내여야 합니다. 핀 질량·3D 형상은 평판 근사이므로, 실제 다듬은 핀은 부품의 실측 질량을 입력하세요.":
    "Estimates axial drag at zero angle of attack for Mach 0–3. Supports a conical nose (length/diameter 3–10), a continuous body of one diameter, and 3 or 4 trapezoidal fins. Fins are assumed to be symmetric wedges with sharp edges, thickness/chord at most 5% across the span and mid-chord sweep within ±10°. Fin mass and the 3D shape use a flat plate, so enter the measured mass of a machined fin.",
  "기존 Mach 0–0.7 모델입니다. 뾰족한 노즈와 유선형 단면의 무경사 핀을 가정합니다. 천음속·초음속 항력은 포함하지 않습니다.":
    "The legacy Mach 0–0.7 model. It assumes a pointed nose and uncanted fins with a streamlined section. Transonic and supersonic drag are not included.",
  "{0}핀 끝·부품 간섭, 돌출물과 박리 항력은 포함하지 않습니다. 지원 범위를 넘는 형상·속도는 오류로 중단됩니다.":
    "{0}Fin tips, part interference, protrusions and separation drag are not included. Shapes and speeds outside the supported range stop with an error.",
  "초음속 원뿔 압력 계산은 NASA 기준표와 대조했습니다. 전체 항력을 NACA 비행시험과 비교하면 Mach 0.9에서 약 40%, Mach 1.2에서 약 10% 크게 나옵니다. Mach 1.2 이하 비행에는 권장 모델을 쓰세요. ":
    "Supersonic cone pressure was checked against NASA reference tables. Compared with NACA flight tests, total drag comes out about 40% high at Mach 0.9 and about 10% high at Mach 1.2. For flights up to Mach 1.2, use the recommended model. ",
  "부품 표면의 등가 모래 거칠기 ks를 반영합니다. 미지정 표면은 매끈한 표면으로 가정하며 Ra는 자동 변환하지 않습니다. 실제 비행에서는 설정한 위치·기상의 레이놀즈수를 매 시간 적용합니다.":
    "Uses the equivalent sand roughness ks of each part's surface. Surfaces without a value are assumed smooth, and Ra is not converted. In flight, the Reynolds number follows the configured position and weather at every moment.",
  "받음각 0° · 기준 대기 {0} K · {1} Pa, A = {2} m²":
    "Angle of attack 0° · reference atmosphere {0} K · {1} Pa, A = {2} m²",
  "연소 후 C_D": "C_D after burn",
  "연소 중 C_D": "C_D during burn",
  "CP는 동체 후단에서 노즈 방향으로 잰 압력중심입니다. C_Lα는 받음각에 따른 양력계수 기울기입니다.":
    "CP is the center of pressure measured from the aft end toward the nose. C_Lα is the lift coefficient slope with angle of attack.",
  "항력 성분 · 모델 가정": "Drag components · model assumptions",
  마찰: "Friction",
  "형상 보정": "Form correction",
  "노즈 압력": "Nose pressure",
  "핀 압력": "Fin pressure",
  "추가 · 연소 후": "Added · after burn",
  "기저 · 연소 후": "Base · after burn",
  "자동 항력을 계산할 수 없습니다. 입력 오류를 확인하세요.":
    "Automatic drag is unavailable. Check the input errors.",
  "항력 미리보기를 계산하고 있습니다.": "Computing the drag preview.",
  "항력 표의 x축은 Mach입니다. 입력한 계수·곡선을 기본 항력으로 사용합니다. 모드를 바꿔도 직접 입력한 값은 보존됩니다.":
    "The x axis of a drag table is Mach. Your coefficients or curves are the base drag. Values you entered are kept when you change the method.",

  // features/rocket/Editor.tsx
  "선택한 부품을 설계에서 삭제합니다.":
    "Deletes the selected part from the design.",
  "선택 부품 삭제": "Delete selected part",
  "사용자 재질": "Custom material",
  "설계 파일 열기": "Open design file",
  "설계 파일 내보내기": "Export design file",
  "로켓 부품": "Rocket parts",
  "로켓 전체 · 항력 · 실측값": "Whole rocket · Drag · Measured values",
  "◈ 모터 · 추진제": "◈ Motor · Propellant",
  "↗ 비행 설정": "↗ Flight settings",
  "▦ 재질": "▦ Materials",
  "부품 추가": "Add part",
  "비행 준비": "Flight setup",
  "파일에서 가져오기": "Import from file",
  "저장한 설계": "Saved designs",
  "저장하면 여기에 표시됩니다.": "Saved designs appear here.",
  "핀 단면": "Fin section",
  형상: "Shape",
  "STEP에서 측정한 단면으로 질량을 계산합니다. 측정점 {0}개 · 끝단/뿌리 두께 비 {1}. 두께는 스팬 중앙의 최댓값입니다. 형상을 바꾸면 측정 단면이 지워집니다.":
    "Mass uses the section measured from STEP: {0} points · tip/root thickness ratio {1}. Thickness is the maximum at mid-span. Changing the shape clears the measured section.",
  "측정 단면 지우고 평판 질량 사용":
    "Clear measured section and use flat-plate mass",
  "측정 단면이 없으면 질량은 일정한 두께의 평판으로 계산합니다.":
    "Without a measured section, mass uses a flat plate of constant thickness.",
  "낙하산 원단 · 줄": "Parachute fabric · Lines",
  "원단의 면밀도(kg/m²)는 원단 면적과 곱하며 두께는 사용하지 않습니다. 줄은 수동 질량 또는 선밀도 × 전체 길이로 계산합니다.":
    "A fabric's areal density (kg/m²) is multiplied by the canopy area, without thickness. Lines use a manual mass, or linear density × total length.",
  "줄 재질": "Line material",
  "수동 줄 질량": "Manual line mass",
  "줄 전체 길이 · 모든 줄의 합": "Total line length · sum of all lines",
  "부품을 선택하세요.": "Select a part.",
  "재질 라이브러리 열기": "Open material library",
  "공력면 종류": "Surface type",
  "위치 기준: 동체 뒤끝 / 노즈 끝 / 트랜지션 앞끝 / 핀 루트 앞전 / 수납 부품 CG / CAD 부피 중심. 단위 m. 실측 관성은 부품 자체 CG 기준입니다.":
    "Position references: tube aft end / nose tip / transition fore end / fin root leading edge / packed part CG / CAD volume center. Unit: m. Measured inertia is about the part's own CG.",

  // features/rocket/FlightRecord.tsx
  "비행 기록 보정 · 항력 × {0} · 추력 × {1} · {2}":
    "Flight record fit · Drag × {0} · Thrust × {1} · {2}",
  "비행 계산에만 곱합니다. 항력표와 추력 곡선에는 원래 값이 표시됩니다. 질량, 핀, 표면을 고치면 배율을 다시 구하세요.":
    "Applied to flights only. The drag tables and thrust curve show the original values. Fit the factors again after correcting the mass, fins or surfaces.",
  "항력 계산 방식이 바뀌어 항력 배율은 적용하지 않습니다.":
    "The drag method has changed, so the drag factor is not applied.",
  "모터 추력이 바뀌어 추력 배율은 적용하지 않습니다.":
    "The motor thrust has changed, so the thrust factor is not applied.",
  "보정 해제": "Remove the fit",
  "비행 기록과 비교": "Compare with a flight record",
  "실제 비행의 고도계 기록을 넣고 실행하면 예측과 비교하고, 기록에 맞는 항력 배율과 추력 배율을 구합니다. 질량, 모터, 레일 방향, 날씨를 그 비행 때의 값으로 먼저 맞추세요.":
    "Add the altimeter record of a real flight and run. UARC compares it with the prediction and fits a drag factor and a thrust factor to it. First set the mass, motor, rail direction and weather to those of that flight.",
  "비행 기록 CSV 열 보기": "Show flight record CSV columns",
  "time_s와 altitude_m 또는 altitude_ft에 발사 전부터의 시각과 발사대 기준 기압고도를 넣으세요. 하강 기록에는 east_m, north_m 또는 latitude_deg, longitude_deg를 추가할 수 있습니다. 위경도는 첫 유효 위치를 발사점으로 씁니다. GPS가 끊긴 행은 두 칸 모두 비우세요.":
    "Provide time_s and altitude_m or altitude_ft from before launch, using barometric height zeroed at the pad. Add east_m, north_m or latitude_deg, longitude_deg for recovery. The first valid geographic fix defines the pad. Leave both fields empty during outages.",
  "{0} · {1}개 관측 · 최고 고도 {2} m · 상승 {3} s":
    "{0} · {1} observations · Apogee {2} m · Climb {3} s",
  "비행 기록 CSV 가져오기": "Import flight record CSV",
  "비행 기록 제거": "Remove flight record",

  // features/rocket/IgnitionCircuit.tsx
  "점화 회로 하나의 계산 결과": "Result for one ignition circuit",
  "편차가 없어도 필요한 점화 전류에 못 미칩니다. 배터리, 전선, 점화기를 다시 확인하세요.":
    "The current is below the required value even without any deviation. Check the battery, wire and igniter.",
  "낙하산 점화 회로": "Parachute ignition circuit",
  "점화 전류 여유 계산": "Calculate the ignition current margin",
  "처음 값은 예시입니다. 실제 회로에서 잰 값과 점화기 자료의 권장 점화 전류를 넣으세요. 접촉 저항에는 납땜, 커넥터, 스위치, 기판 저항을 모두 더합니다. 오래되거나 차가운 배터리는 내부 저항이 더 큽니다.":
    "The starting values are examples. Enter values measured on your circuit and the recommended firing current from the igniter's data. The joint resistance adds up solder joints, connectors, switches and board traces. An old or cold battery has a higher internal resistance.",
  "낙하산마다 점화기 하나가 있는 회로를 쓰고, 배터리는 함께 쓴다고 가정합니다. 몬테카를로를 켜면 전류가 부족한 비행에서는 그 낙하산이 펴지지 않습니다. 모터 사출이나 예비 회로는 계산하지 않습니다. 결과가 좋아도 실제 회로로 지상 점화 시험을 하세요.":
    "Each parachute is assumed to have its own circuit with one igniter, and all circuits share one battery. With Monte Carlo on, a parachute stays closed in trials where its current is too low. Motor ejection and backup circuits are not modelled. Test the real circuit on the ground even if the result looks good.",
  "{0}번 중 0번": "0 of {0}",
  "{0}번 중 {1}번 ({2}%)": "{1} of {0} ({2}%)",
  "점화 전류": "Firing current",
  "점화 전류 하위 5%": "Firing current, 5th percentile",
  "필요한 전류": "Required current",
  "전체 저항 (전선)": "Total resistance (wire)",
  "더 늘어도 되는 저항": "Spare resistance",
  "점화 중 배터리 전압": "Battery voltage while firing",
  "전류가 부족한 표본": "Samples with too little current",
  "배터리 전압": "Battery voltage",
  "배터리 전압 표준편차": "Battery voltage standard deviation",
  "배터리 내부 저항": "Battery internal resistance",
  "점화기까지 전선 길이 (한 방향)": "Wire length to the igniter (one way)",
  "전선 굵기 (AWG)": "Wire gauge (AWG)",
  "납땜·커넥터·스위치 저항 합계":
    "Joint, connector and switch resistance, total",
  "납땜·커넥터·스위치 저항 표준편차":
    "Joint, connector and switch resistance standard deviation",
  "점화기 저항": "Igniter resistance",
  "점화기 저항 표준편차": "Igniter resistance standard deviation",
  "필요한 점화 전류": "Required firing current",
  "{0}회 중 {1}회는 점화 전류가 부족해 낙하산이 펴지지 않았습니다. 이 비행의 착지점도 분포에 들어 있으며 그림에서 빈 원으로 표시합니다.":
    "In {1} of {0} trials the firing current was too low and a parachute stayed closed. Their landing points are included in the distribution and drawn as open circles.",

  // features/rocket/FlightAnalysis.tsx
  "몬테카를로 분석": "Monte Carlo analysis",
  "기준 비행 후 반복 계산": "Repeat after the nominal flight",
  "권장 표준편차는 형상 기반 항력(Mach 0–1.2)과 상용 모터를 쓸 때의 값입니다. 공개된 학생 로켓 11대 중 10대의 실제 최고 고도가 이 값으로 계산한 5~95% 범위에 들었습니다. 직접 측정한 값이 있으면 바꾸세요. 낙하산 값은 비행 자료로 확인하지 못했습니다.":
    "The recommended standard deviations are for geometry-based drag (Mach 0–1.2) and a commercial motor. With them, the real apogee of 10 out of 11 published student rockets fell inside the 5–95% range. Replace them with your own measurements when you have them. The parachute values have not been checked against flight data.",
  "권장 표준편차 적용": "Apply recommended deviations",
  "고도계 표시 최고 고도": "Altimeter apogee reading",
  "고도계 표시 최고 고도는 발사대에서 0으로 맞춘 기압고도계가 읽을 값입니다. 기압고도계는 표준대기를 가정하므로 더운 날에는 실제보다 낮게, 추운 날에는 높게 읽습니다. 비행 기록과 비교할 때는 이 값을 쓰세요.":
    "The altimeter apogee reading is what a barometric altimeter zeroed on the pad would show. It assumes the standard atmosphere, so it reads low on a warm day and high on a cold day. Use this value when you compare with a flight record.",
  "형상 기반 Cd₀ · Mach 0–1.2 (권장)":
    "Geometry-based Cd₀ · Mach 0–1.2 (recommended)",
  "보트테일 압력": "Boattail pressure",
  "Mach 0–1.2의 영 받음각 축방향 항력 추정입니다. 아음속 항목(마찰, 기저, 핀 가장자리, 핀과 동체의 간섭, 발사 안내 부품)에 음속 근처의 노즈·핀·보트테일 파동 항력과 기저 항력 증가를 더합니다. 원뿔, 오자이브, 포물선, Haack 계열 노즈를 지원합니다. 공개된 학생 로켓 11대의 최고 고도와 비교한 오차는 평균 −5%, 범위 −19~+14%였습니다. 핀 단면에 따라 고도가 10% 이상 달라지므로 실제 단면을 꼭 고르세요.":
    "Zero-incidence axial drag estimate for Mach 0–1.2. To the subsonic terms (friction, base, fin edges, fin–body interference, launch guides) it adds nose, fin and boattail wave drag and the base drag rise near Mach 1. Conical, ogive, parabolic and Haack noses are supported. Against the apogees of 11 published student rockets the error averaged −5%, ranging from −19 to +14%. The fin section changes the apogee by more than 10%, so choose the real one.",
  "바람 전환 높이가 0이면 모든 고도에서 같은 편차를 씁니다. 양수이면 발사대에서 전환 높이까지 지상과 상층의 독립 편차를 선형으로 섞습니다. 상층 표준편차는 두 방향에 각각 적용합니다. 질량은 모터를 제외하며, 관성도 같은 비율로 변합니다.":
    "At zero transition height, one wind offset applies to all levels. Otherwise the ground offsets blend linearly into independent upper offsets up to that height above the pad. The upper spread applies to each axis. Mass excludes the motor and inertia scales with it.",
  "최고점에서 계산을 종료하면 착륙 분포를 볼 수 없습니다.":
    "Stopping at apogee leaves no landing distribution.",
  "센서 기록 · 기준 비행": "Sensor recording · nominal flight",
  "센서 난수 시드": "Sensor random seed",
  "기준 비행이 끝나면 궤적을 센서 주기에 맞춰 보간합니다. 가속도계와 자이로스코프는 6자유도에서 기체 축을 사용합니다. 기록은 비행 결과에서 CSV로 내보낼 수 있습니다.":
    "After the nominal flight, the trajectory is interpolated at each sensor's rate. The accelerometer and gyroscope use body axes in 6 degrees of freedom. Export recordings as CSV from the flight results.",

  // features/rocket/Joints.tsx
  고정: "Fixed",
  "축 방향 이동": "Axial slide",
  "축 둘레 회전": "Axial rotation",
  "꼬리 쪽 끝": "Aft end",
  무게중심: "Center of mass",
  "기수 쪽 끝": "Fore end",
  "허용 범위 최소": "Minimum allowed",
  "허용 범위 최대": "Maximum allowed",
  "조립 구속": "Assembly joint",
  "이 부품의 위치는 구속으로 계산합니다. 직접 입력한 위치는 구속을 해제할 때까지 쓰지 않습니다.":
    "The joint computes this part's position. The position you entered is not used until you release the joint.",
  "이 부품의 위치는 구속으로 계산합니다. 직접 입력한 위치와 축 외 위치는 구속을 해제할 때까지 쓰지 않습니다.":
    "The joint computes this part's position. The position and off-axis position you entered are not used until you release the joint.",
  "계산된 위치 {0} m": "Computed position {0} m",
  "· 축 외 {0} m": "· off-axis {0} m",
  "구속 종류": "Joint type",
  "대상 부품": "Target part",
  "축 방향 간격 · 기수 쪽이 +": "Axial gap · + toward the nose",
  "대상 축 기준 {0}": "{0} from the target axis",
  "축 둘레 각도": "Angle about the axis",
  "현재 위치로 구속 해제": "Release joint at current position",
  "구속만 삭제": "Delete joint only",
  "다른 부품을 따라가게 합니다. 현재 위치를 유지한 채 구속을 만듭니다.":
    "Makes this part follow another. The joint keeps the current position.",
  "구속 추가": "Add joint",
  모터: "Motor",
  "간섭 검사": "Interference check",
  "부품이 0.1 mm보다 깊게 겹치는지 확인합니다. 맞닿은 면은 간섭으로 보지 않습니다. 핀은 직사각 판으로 검사합니다.":
    "Finds parts that overlap by more than 0.1 mm. Touching faces do not count. Fins are checked as rectangular plates.",
  "검사 중…": "Checking…",
  "{0} · 형체 {1}개 · {2}쌍": "{0} · {1} bodies · {2} pairs",
  "간섭 {0}건": "{0} interferences",
  "간섭 없음": "No interference",
  "약 {0} cm³ · z {1} mm": "about {0} cm³ · z {1} mm",
  "크기가 없어 제외: {0}": "Skipped, no size: {0}",

  // features/rocket/LibraryManager.tsx
  "설치 중…": "Installing…",
  "{0} 설치 확인": "{0} installed",
  "Arduino 목록 검색 중…": "Searching the Arduino index…",
  "검색 결과가 없습니다. 이름과 버전을 확인하세요.":
    "No results. Check the name and version.",
  "설치 목록 확인 중…": "Checking installed libraries…",
  "가상 하드웨어 · 라이브러리": "Virtual hardware · Libraries",
  "PC에서 센서 레지스터와 LoRa·XBee 통신을 시험할 수 있습니다. 설치한 소스는 이 PC에 보관하며 일반 비행 계산에는 적용되지 않습니다.":
    "Test sensor registers and LoRa or XBee links on this PC. Installed sources stay on this PC and do not affect normal flight simulations.",
  "PC 벤치용 드라이버": "Drivers for the PC bench",
  설치됨: "Installed",
  필요: "Required",
  "드라이버 4종 확인 완료. PC 벤치 빌드에서":
    "All four drivers verified. For the PC bench build, use",
  "를 사용하세요.": ".",
  "드라이버 4종 설치": "Install 4 drivers",
  "통신 검증용 드라이버": "Driver for radio verification",
  "RadioLib 설치": "Install RadioLib",
  "SX1262·SX1276 SPI 시험에 사용합니다. 센서 레지스터와 UART·XBee 시험은 추가 설치 없이 실행할 수 있습니다.":
    "Used for SX1262 and SX1276 SPI tests. Sensor register, UART and XBee tests need no extra installation.",
  소스의: "Commands to run in the source's",
  "폴더에서 실행할 명령": "folder",
  "외부 라이브러리 설치": "Install external library",
  "가져올 위치": "Source",
  "Arduino 라이브러리 목록": "Arduino library index",
  "GitHub 공개 저장소": "Public GitHub repository",
  "로컬 ZIP 파일": "Local ZIP file",
  "라이브러리 이름 또는 이름@버전": "Library name or name@version",
  "예: MPU9250@0.4.8": "e.g. MPU9250@0.4.8",
  검색: "Search",
  "{0} {1} 설치": "Install {0} {1}",
  설치: "Install",
  "저장소 주소": "Repository address",
  "태그, 브랜치 또는 커밋": "Tag, branch or commit",
  "ZIP의 SHA-256 (선택)": "SHA-256 of the ZIP (optional)",
  "64자리 16진수 SHA-256을 입력하세요.":
    "Enter a 64-digit hexadecimal SHA-256.",
  "GitHub에서 설치": "Install from GitHub",
  "library.properties 또는 library.json을 담은 ZIP을 선택하세요. 최대 32 MiB입니다.":
    "Choose a ZIP containing library.properties or library.json. At most 32 MiB.",
  "ZIP 선택 및 설치": "Choose and install ZIP",
  "일반 라이브러리는 의존성을 각각 설치하세요. 설치한 코드를 자동으로 빌드하거나 실행하지 않습니다.":
    "Install the dependencies of general libraries separately. Installed code is never built or run automatically.",
  "설치 목록 {0}개": "{0} installed",
  새로고침: "Refresh",
  "소스 폴더": "Source folder",

  // features/rocket/Materials.tsx
  "밀도는 질량·CG·관성에 반영됩니다. 사용 중인 재질은 삭제하거나 밀도 단위를 변경할 수 없습니다. 표면 마감은 각 동체·공력면에서 지정합니다.":
    "Density affects mass, CG and inertia. A material in use cannot be deleted or change its density unit. Set the surface finish on each body tube or aerodynamic surface.",
  "재질 라이브러리": "Material library",
  "재질 목록을 불러오지 못했습니다: {0}": "Could not load the materials: {0}",
  "재질 목록을 불러오고 있습니다.": "Loading materials.",
  "제조사·공공·학술 자료로 확인한 재질 {0}종 · 자료 확인일 {1}":
    "{0} materials from manufacturer, public and academic sources · checked {1}",
  "재질 검색 · 이름 / 종류 / 밀도 단위":
    "Search materials · name / type / density unit",
  "라이브러리 재질": "Library materials",
  "검색 결과가 없습니다.": "No results.",
  "재질별 물성·표면 자료": "Property and surface sources by material",
  "참고 문서는 각각의 제품·조건에 적용됩니다. 라이브러리 전체의 밀도를 제조사가 인증한 것은 아닙니다.":
    "Each reference applies to its own product and conditions. Manufacturers have not certified the densities of the whole library.",
  "{0}을 설계 재질에 추가했습니다.": "Added {0} to the design's materials.",
  "선택 재질을 설계에 추가": "Add selected material to design",
  "자료 적용 범위 · 미확인 항목": "Scope of the data · unverified items",
  "사용자 재질 추가": "Add custom material",
  "새 사용자 재질 이름": "Name of the new material",
  "새 재질 밀도 종류": "Density type of the new material",
  "새 재질 {0}": "New material's {0}",
  "0보다 큰 유한한 값을 입력하세요. 원단은 면밀도, 줄은 선밀도를 사용합니다. 밀도 종류를 바꾸면 입력값을 다시 지정해야 합니다.":
    "Enter a finite value above 0. Fabric uses areal density and lines use linear density. Changing the density type clears the value.",
  "추가한 재질은 이 설계와 함께 저장·내보내집니다. 설계에는 최대 64개의 재질을 저장할 수 있습니다.":
    "Added materials are saved and exported with this design. A design holds at most 64 materials.",
  "이 설계의 재질": "Materials in this design",
  "밀도 종류": "Density type",
  "출처의 참고 밀도": "Reference density from the source",
  "사용자 수정값 · 원래 밀도 {0} {1}":
    "Edited value · original density {0} {1}",
  "재질 삭제": "Delete material",
  "외부 표면 마감": "Outer surface finish",
  "표면 마감 선택": "Choose surface finish",
  "사용자 표면": "Custom surface",
  "미지정 · 표면 자료 없음": "Not set · no surface data",
  "직접 입력": "Direct input",
  "표면 마감 목록을 불러오지 못했습니다: {0}":
    "Could not load the surface finishes: {0}",
  "거칠기 정의": "Roughness definition",
  "기존 파일 · OpenRocket 모델 높이": "Legacy file · OpenRocket model height",
  "등가 모래입자 거칠기 · ks": "Equivalent sand-grain roughness · ks",
  "측정 산술평균 거칠기 · Ra": "Measured arithmetic mean roughness · Ra",
  "표면 거칠기": "Surface roughness",
  "기본 거칠기 표는 제공하지 않습니다. 완성된 부품의 실측값이나 독립 자료를 입력하세요. Ra·ks·기존 모델 높이는 자동 변환하지 않습니다. 표면 자료는 저장되며, 형상 기반 자동 항력 모드에서는 ks를 사용합니다. 직접 입력한 항력계수·곡선은 변경하지 않습니다.":
    "No default roughness table is provided. Enter a measurement of the finished part or independent data. Ra, ks and legacy model heights are not converted. Surface data is saved, and geometry-based automatic drag uses ks. Drag coefficients and curves you entered do not change.",

  // features/rocket/OpenRocket.tsx
  "OpenRocket 가져오기 (.ork)": "Import OpenRocket (.ork)",
  "현재 발사 환경·비행·모터·항력 설정을 사용해 부품을 변환합니다. 파일의 비행 설정을 자동 추정하지 않습니다.":
    "Converts the parts using the current launch environment, flight, motor and drag settings. The file's flight settings are not inferred.",
  "가져올 낙하산의 전개 조건": "Trigger for the imported parachute",
  "지정 안함 · 낙하산이 없는 설계": "Not set · design without a parachute",
  "하강 중 지정 AGL 고도": "AGL altitude during descent",
  "전개 고도": "Deployment altitude",
  "처리 중 설계가 바뀌었습니다. 파일을 다시 선택하세요.":
    "The design changed during processing. Choose the file again.",
  "변환 중…": "Converting…",
  ".ork 선택 · 변환 미리보기": "Choose .ork · preview conversion",
  "{0} · {1}개 부품": "{0} · {1} parts",
  "설정이 바뀌었습니다. 다시 가져오세요.": "Settings changed. Import it again.",
  "이 설계 적용": "Apply this design",

  // features/rocket/Rocket3D.tsx
  "WebGL 컨텍스트를 잃어 2D로 전환했습니다.":
    "Lost the WebGL context, so the view switched to 2D.",
  "로켓 3D 형상": "Rocket 3D view",

  // features/rocket/RocketView.tsx
  "로켓 보기": "Rocket view",
  "내부 표시": "Show internals",
  "CAD 조립 도구": "CAD assembly tool",
  이동: "Move",
  회전: "Rotate",
  "최신 설계": "Up to date",
  "계산 중 · 이전 형상": "Computing · previous shape",
  "입력 확인 · 이전 형상": "Check input · previous shape",
  "3D 엔진을 불러오는 중…": "Loading the 3D engine…",
  "로켓 2D 측면도": "Rocket 2D side view",
  "CG · 기체만": "CG · airframe only",
  "점화 시 무게중심": "Center of gravity at ignition",
  "CG · 점화 시": "CG · at ignition",
  "압력중심 · Mach {0}": "Center of pressure · Mach {0}",
  "좌표와 치수 안내": "Axes and dimension guide",
  "좌표 안내 닫기": "Close axes guide",
  "기준점 · z = {0} m · r = {1} m": "Origin · z = {0} m · r = {1} m",
  "꼬리 → 노즈 ·": "tail → nose ·",
  "중심축 → 바깥": "axis → outward",
  "2D는 측면 투영입니다. 면에 수직인 치수는 3D에서 확인하세요.":
    "2D is a side projection. Check dimensions normal to the view in 3D.",
  "기체 CG": "Airframe CG",
  "CG 축 외 X · Y": "CG off-axis X · Y",
  "관성 I₁₁": "Inertia I₁₁",
  "압력중심 CP · M {0}": "Center of pressure CP · M {0}",
  "안정 여유{0}": "Stability margin{0}",
  " · 점화 → 연소 종료": " · ignition → burnout",
  " · 모터 없음": " · no motor",
  "안정 여유 = (모터 포함 CG − CP) ÷ 최대 지름. 작은 받음각의 저속 값이며 1 cal 이상을 권장합니다. 기체 CG·관성은 모터 제외. 내부 형상은 배치 확인용 근사이며 구조·열 해석을 나타내지 않습니다.":
    "Stability margin = (CG with motor − CP) ÷ maximum diameter, at low speed and small angles of attack. At least 1 cal is recommended. Airframe CG and inertia exclude the motor. Internal shapes only approximate the layout and are not a structural or thermal analysis.",
  "설계 형상을 계산하고 있습니다.": "Computing the design shape.",

  // features/rocket/SensorSettings.tsx
  "{0} 축별 입력": "{0} input per axis",
  "공통값으로 바꾸면 X축 값을 사용합니다.":
    "Switching to a common value uses the X axis.",
  "{0} 프리셋": "{0} preset",
  "직접 입력 · 현재 값 유지": "Direct input · keep current values",
  "{0} · 저장된 값": "{0} · saved values",
  "사용자 수정": "edited",
  "프리셋 적용": "preset applied",
  "공식 데이터시트": "Official datasheet",
  "프리셋 복원": "Restore preset",
  "{0} 측정 주파수": "{0} sampling rate",
  "{0} 장착 위치": "{0} mounting position",
  "기압계 잡음 입력 방식": "Barometer noise input",
  "측정당 RMS 잡음": "RMS noise per sample",
  "잡음 밀도": "Noise density",
  "기압계 RMS 잡음": "Barometer RMS noise",
  "{0} 잡음 밀도": "{0} noise density",
  "{0} 잡음 대역폭 지정": "Set {0} noise bandwidth",
  "{0} 잡음 대역폭": "{0} noise bandwidth",
  "측정당 RMS 잡음 = 잡음 밀도 × √({0})":
    "RMS noise per sample = noise density × √({0})",
  "측정 주파수": "sampling rate",
  "잡음 대역폭": "noise bandwidth",
  "{0} 바이어스": "{0} bias",
  "프리셋을 선택하거나 복원하면 측정 주파수와 잡음 설정이 바뀌고 바이어스는 0으로 돌아갑니다. 장착 위치는 유지됩니다. 모든 값을 수정할 수 있습니다.":
    "Choosing or restoring a preset changes the sampling rate and noise, and resets bias to 0. The mounting position is kept. You can edit every value.",
  "프리셋을 불러오지 못했습니다. {0}": "Could not load the presets. {0}",

  // features/rocket/Settings.tsx
  "모터 · 추진제": "Motor · Propellant",
  "모터 종류": "Motor type",
  "모터 없음 · 무추진 비행": "No motor · unpowered flight",
  "종류를 바꾸면 공통 입력을 유지합니다. 새로 생기는 값은 예시이므로 실제 모터 사양으로 수정하세요. 같은 편집 화면에서 이전 종류로 돌아가면 해당 설정을 복원합니다.":
    "Changing the type keeps the common inputs. New values are examples, so replace them with your motor's specification. Returning to an earlier type in this editor restores its settings.",
  "추진 설정": "Propulsion settings",
  탱크: "Tanks",
  "건조 질량·관성은 추진제를 제외합니다. 위치는 모터 좌표계 기준이며 장착 위치는 기체 좌표계 기준입니다.":
    "Dry mass and inertia exclude propellant. Positions use the motor's axes; the mounting position uses the body axes.",
  "탱크는 액체·하이브리드 모터에서 사용합니다.":
    "Liquid and hybrid motors use tanks.",
  "탱크 {0}": "Tank {0}",
  "이 탱크 삭제": "Delete this tank",
  "탱크 추가": "Add tank",
  "질량 곡선은 시간(s)·질량(kg)입니다. 밀도·질량·치수를 실제 값으로 지정하고 모터 연소 시간 전체를 포함하세요.":
    "Mass curves use time (s) and mass (kg). Enter actual densities, masses and dimensions, and cover the whole motor burn.",
  "로켓 전체": "Whole rocket",
  "실측 질량·CG·관성은 모터를 제외한 기체 전체 값입니다. 실측 CG는 축 방향 위치이며 축 외 위치는 부품 배치에서 계산합니다.":
    "Measured mass, CG and inertia describe the whole airframe without the motor. Measured CG is an axial position; the off-axis position comes from the part layout.",
  "비행 설정": "Flight settings",
  "계산기 · 초기 상태": "Solver · initial state",
  "초기 상태: t(s), x/y/z(m, z는 ASL), vx/vy/vz(m/s), 단위 쿼터니언 e0~e3, 각속도 ω1~ω3(rad/s). 허용 오차 13성분은 시간 t를 제외한 같은 순서입니다.":
    "Initial state: t (s), x/y/z (m, z is ASL), vx/vy/vz (m/s), unit quaternion e0–e3, angular rates ω1–ω3 (rad/s). The 13 tolerances follow the same order without t.",
  "최소 시간 간격은 LSODA에서만 사용합니다. 다른 계산기에서는 적용되지 않습니다.":
    "The minimum time step applies to LSODA only. Other solvers ignore it.",
  "RocketPy 직접 자료 모드는 실행 시 원격 자료를 읽을 수 있습니다. 현재 입력한 좌표·시각과 자료 변수를 확인하세요. 수치를 고정해 보존하려면 위의 기상 가져오기나 CSV·Excel을 사용하세요.":
    "RocketPy direct data can read remote data when you run. Check the coordinates, time and variables you entered. To keep fixed values, use online weather or a CSV or Excel file above.",

  // features/rocket/StepRocket.tsx
  "노즈 반경 RMS 오차 {0}%": "Nose radius RMS error {0}%",
  "제외한 내부 솔리드 #{0}": "Excluded internal solids #{0}",
  "STEP 변환 결과": "STEP conversion result",
  "{0} · 분류 완료": "{0} · classified",
  "지름 {0} · 길이 {1}": "Diameter {0} · length {1}",
  "{0} · 길이 {1}": "{0} · length {1}",
  "뒤쪽 지름 {0} → 앞쪽 지름 {1} · 길이 {2}":
    "Aft diameter {0} → fore diameter {1} · length {2}",
  "{0} {1}개 · 폭 {2} · 뿌리 시위 {3}":
    "{1} {0} fins · span {2} · root chord {3}",
  타원형: "elliptical",
  사다리꼴: "trapezoidal",
  "· 끝 시위 {0}": "· tip chord {0}",
  "{0} · 두께 {1}": "{0} · thickness {1}",
  "모터 제외 질량 {0} kg · 후단 기준 무게중심 {1}":
    "Mass without motor {0} kg · center of mass from aft end {1}",
  "기준 대기 · Mach {0}": "Reference atmosphere · Mach {0}",
  "항력계수 연소 중 {0} · 연소 후 {1}":
    "Drag coefficient during burn {0} · after burn {1}",
  "후단 기준 압력중심 {0} · 양력 기울기 {1} /rad":
    "Center of pressure from aft end {0} · lift slope {1} /rad",
  "최초 STEP 변환 기록": "Original STEP conversion record",
  "비행 전 모터를 선택하세요.": "Choose a motor before the flight.",
  "지형·기상 자료를 갱신하고 있습니다.": "Updating terrain and weather data.",
  "전체 로켓 STEP 가져오기": "Import whole rocket STEP",
  "기체 전체가 아닌 부품 파일이면 아래 CAD 부품 추가에서 여세요. 형상과 질량을 그대로 쓸 수 있습니다.":
    "If the file is a part and not a complete airframe, open it with Add CAD part below. Its shape and mass are used as they are.",
  "노즈콘·원통 동체·원뿔형 트랜지션과 보트테일·대칭 단면 핀을 편집 가능한 부품으로 변환합니다. 적용 전에 재질과 기존 모터, 탑재물, 발사 조건을 확인하세요.":
    "Converts nose cones, cylindrical bodies, conical transitions and boattails, and fins with symmetric sections into editable parts. Before applying, check materials, the existing motor, payload and launch conditions.",
  "기체 분석 중…": "Analyzing airframe…",
  "전체 STEP 선택": "Choose whole STEP",
  "적용 후 비행 실행": "Apply and run flight",
  "설계에 적용": "Apply to design",
  "가져온 원본 · {0}": "Imported source · {0}",

  // features/rocket/Su2Controls.tsx
  "외형 검사 중…": "Checking the outer shape…",
  "0.05~3 사이에서 마하수 2~16개를 오름차순으로 입력하세요.":
    "Enter 2 to 16 Mach numbers from 0.05 to 3 in increasing order.",
  "반복 한도는 400~10,000 사이 정수로 입력하세요.":
    "Enter an iteration limit from 400 to 10,000 as an integer.",
  "이 핀 단면을 대신할 근사 단면을 선택하세요.":
    "Choose an approximate section for this fin section.",
  "해석 도중 설계가 변경되어 결과를 적용하지 않았습니다.":
    "The design changed during the analysis, so the result was not applied.",
  "SU2 · 전체 기체 CFD 해석": "SU2 · whole-airframe CFD",
  "STEP에서 변환한 외형을 사용합니다. 등간격 핀 한 세트와 닫힌 후단을 가정합니다. 아음속에서는 보트테일이 없어도 전체 항력을 크게 예측할 수 있습니다. 최고 마하수가 1.2 이하라면 형상 기반 모델을 먼저 검토하세요. 기존 3차원 해석은 보트테일의 항력 감소 효과를 특히 마하 1 부근과 초음속에서 크게 예측합니다. Gmsh 5.0.0(40~50 MB)이나 SU2 8.6.0(약 30 MB)이 없으면 첫 해석 때 공식 배포판을 자동으로 내려받아 앱 데이터 폴더에 설치합니다.":
    "Uses the outer shape converted from STEP. Assumes one set of evenly spaced fins and a closed aft end. In subsonic flow it can greatly overpredict total drag even without a boattail; if the highest Mach number is 1.2 or less, consider the geometry-based model first. The original 3D analysis overpredicts how much a boattail reduces drag, especially near Mach 1 and in supersonic flow. If Gmsh 5.0.0 (40–50 MB) or SU2 8.6.0 (about 30 MB) is missing, the first analysis downloads the official release into the app data folder.",
  "마하수 (쉼표로 구분)": "Mach numbers (comma-separated)",
  "핀 단면 형상": "Fin section shape",
  "근사 단면 선택": "Choose approximate section",
  "격자 밀도": "Mesh density",
  "빠른 확인": "Quick check",
  표준: "Standard",
  세밀: "Fine",
  "동체·바닥 벽면 격자": "Body and base wall mesh",
  "끄기 · 기존 3차원 SA": "Off · original 3D SA",
  "축대칭 SST + 3차원 핀 SA": "Axisymmetric SST + 3D fin SA",
  "축대칭 SA + 3차원 핀 SA": "Axisymmetric SA + 3D fin SA",
  "마하수마다 동체와 바닥 압력을 별도로 계산합니다. 핀이 후류에 주는 영향은 빠집니다. 두 해석이 모두 수렴하고 동체의 최대 y+가 5 미만일 때만 적용합니다.":
    "Computes body and base pressure separately at each Mach number, without the fins' effect on the wake. The result applies only if both analyses converge and the body's maximum y+ is below 5.",
  "해석별 최대 반복 횟수": "Maximum iterations per analysis",
  "받음각 0°에서 압력항력(충격파·형상·기저 후류)을 SU2로 계산하고 압축성 난류 마찰항력을 결합해 기존 항력을 대체합니다. {0}천음속·초음속 비행에서는 실제 가공한 쐐기 또는 육각 베벨 핀 단면을 선택하세요.":
    "SU2 computes pressure drag at 0° angle of attack (shock, form and base wake). Compressible turbulent friction is added, and the sum replaces the existing drag. {0}For transonic or supersonic flight, choose the wedge or hexagonal bevel section you actually machined.",
  "비행을 실행하면 이 값에 받음각 보정을 적용합니다. ":
    "Flights apply the angle-of-attack correction to this value. ",
  "해석 취소": "Cancel analysis",
  "SU2 해석 후 비행 실행": "Analyze with SU2, then run flight",
  "해석 결과 미리보기": "Preview analysis result",
  "축대칭 동체 {0} + 3차원 핀 SA": "Axisymmetric body {0} + 3D fin SA",
  "Gmsh {0} · {1} · 대칭 구간 1/{2} · 셀 {3}개 · 최소 SICN {4}":
    "Gmsh {0} · {1} · symmetric sector 1/{2} · {3} cells · minimum SICN {4}",
  "품질이 낮은 사면체가 있습니다. 다른 격자 밀도로 계산한 항력과 비교하세요.":
    "Some tetrahedra have low quality. Compare the drag with another mesh density.",
  "아음속 항력 과대평가 주의": "Subsonic drag may be overpredicted",
  "보트테일이 없는 두 기체를 마하 0.9에서 비교했을 때 기존 SU2 3차원 세밀 격자로 계산한 전체 항력계수가 비행시험값(NACA RM L53I01)보다 32~59% 높았습니다. 최고 마하수가 1.2 이하이고 기체 형상이 맞으면 형상 기반 모델(transonic_v1)을 권장합니다.":
    "For two airframes without a boattail at Mach 0.9, total drag from the original fine 3D SU2 mesh was 32–59% above flight tests (NACA RM L53I01). If the highest Mach number is 1.2 or less and the shape fits, use the geometry-based model (transonic_v1).",
  "받음각 0° 전체 항력 · 기준 면적 {0} m²":
    "Total drag at 0° angle of attack · reference area {0} m²",
  "압력 Cd": "Pressure Cd",
  "마찰 Cd": "Friction Cd",
  "3D 반복": "3D iterations",
  "3D Cd 변동폭": "3D Cd range",
  "바닥 압력 항력계수 비교 · 축대칭 {0} · 셀 {1}개":
    "Base pressure drag comparison · axisymmetric {0} · {1} cells",
  "3D 바닥 Cd": "3D base Cd",
  "축대칭 바닥 Cd": "Axisymmetric base Cd",
  "최대 y+": "Maximum y+",
  "축대칭 반복": "Axisymmetric iterations",
  "Cd 변동폭": "Cd range",
  "두 값 모두 계산값입니다. 전체 항력에는 바닥을 포함한 축대칭 동체 압력과 3차원 핀 압력을 사용합니다. 핀이 동체 후류에 주는 영향은 반영되지 않습니다.":
    "Both values are computed. Total drag uses the axisymmetric body pressure, including the base, and the 3D fin pressure. The fins' effect on the body wake is not included.",
  "{0}Mach {1} 미만은 첫 압력항력을 유지하고 Mach {2} 초과 시 중단합니다. 두 연소 상태에 같은 닫힌 후단 압력항력을 적용합니다. CP와 양력 기울기는 RocketPy 계산값입니다.":
    "{0}Below Mach {1} the first pressure drag is held; above Mach {2} the simulation stops. Both burn states use the same closed-base pressure drag. CP and lift slope come from RocketPy.",
  "CFD 압력항력을 마하수별로 선형 보간하고 비행 고도의 레이놀즈수에 따른 압축성 난류 마찰항력을 더합니다. ":
    "CFD pressure drag is interpolated linearly by Mach, and compressible turbulent friction for the Reynolds number at flight altitude is added. ",
  "마지막 60회 평균 Cd를 선형 보간합니다. ":
    "The mean Cd of the last 60 iterations is interpolated linearly. ",
  "표의 기준 대기는 288.15 K, 101325 Pa · 받음각 0°입니다. 배기 제트와 자연 층류-난류 천이는 포함하지 않으므로 격자 밀도를 바꾸어 민감도를 확인하세요.":
    "The table's reference atmosphere is 288.15 K, 101325 Pa · angle of attack 0°. The exhaust jet and natural transition are not included, so check sensitivity with another mesh density.",

  // lib/modules.ts
  "UART 115200 baud · NMEA 5 Hz · 전원 4.7–5.2 V · 200 mA 미만":
    "UART 115200 baud · NMEA 5 Hz · 4.7–5.2 V supply · below 200 mA",
  "UART 9600 baud · 무선 2.4 kbps · 기본 873.125 MHz · 22 dBm · 전원 3.0–5.5 V. 기본 주파수는 국내 비면허 대역(917–923.5 MHz) 밖이므로 채널을 67–73으로 바꾸세요.":
    "UART 9600 baud · 2.4 kbps over the air · 873.125 MHz default · 22 dBm · 3.0–5.5 V supply. The default is outside Korea's unlicensed band (917–923.5 MHz); set channel 67–73 there.",
  "입력 4.5–40 V · 출력 최대 3 A · 5 V 출력은 입력 7 V 이상 필요":
    "4.5–40 V input · up to 3 A output · a 5 V output needs at least 7 V in",
  "UART 38400 baud · NMEA 1 Hz · 칩 전원 2.7–3.6 V":
    "UART 38400 baud · NMEA 1 Hz · 2.7–3.6 V at the chip",
  "UART 9600 baud · NMEA 1 Hz · 칩 전원 2.7–3.6 V":
    "UART 9600 baud · NMEA 1 Hz · 2.7–3.6 V at the chip",
  "UART 9600 baud · 무선 2.4 kbps · 기본 868.125 MHz · 22 dBm. 기본 주파수는 국내 비면허 대역(917–923.5 MHz) 밖이므로 채널을 67–73으로 바꾸세요.":
    "UART 9600 baud · 2.4 kbps over the air · 868.125 MHz default · 22 dBm. The default is outside Korea's unlicensed band (917–923.5 MHz); set channel 67–73 there.",
  "UART 9600 baud · 무선 2.4 kbps · 410–441 MHz(기본 433 MHz) · 20 dBm. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.":
    "UART 9600 baud · 2.4 kbps over the air · 410–441 MHz (433 MHz default) · 20 dBm. Check that your country allows the frequency and power.",
  "UART 9600 baud · 무선 15 kbps · 기본 433.4 MHz · 20 dBm · 전원 3.2–5.5 V. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.":
    "UART 9600 baud · 15 kbps over the air · 433.4 MHz default · 20 dBm · 3.2–5.5 V supply. Check that your country allows the frequency and power.",
  "UART 57600 baud · 무선 64 kbps · 433 또는 915 MHz · 20 dBm · 전원 5 V. 국내에서 쓸 수 있는 주파수와 출력인지 확인하세요.":
    "UART 57600 baud · 64 kbps over the air · 433 or 915 MHz · 20 dBm · 5 V supply. Check that your country allows the frequency and power.",
  "SX1276 SPI · 868/915 MHz · 최대 20 dBm · 전원 1.8–3.7 V":
    "SX1276 SPI · 868/915 MHz · up to 20 dBm · 1.8–3.7 V supply",
  "SPI · 2.4 GHz · 0.25–2 Mbps · 최대 0 dBm · 전원 1.9–3.6 V":
    "SPI · 2.4 GHz · 0.25–2 Mbps · up to 0 dBm · 1.9–3.6 V supply",
  "입력 4.5–28 V · 출력 최대 3 A": "4.5–28 V input · up to 3 A output",
  "입력 8–36 V · 출력 최대 5 A": "8–36 V input · up to 5 A output",
  "출력 5 V · 최대 1.5 A · 입력 최대 35 V. 입력이 출력보다 2 V쯤 높아야 하고, 남는 전압은 열이 됩니다.":
    "5 V output · up to 1.5 A · 35 V input at most. The input must be about 2 V higher than the output, and the excess turns into heat.",
  "출력 최대 1 A · 입력 최대 15 V. 입력이 출력보다 1.3 V 이상 높아야 합니다.":
    "Up to 1 A output · 15 V input at most. The input must be at least 1.3 V higher than the output.",
  "9축 자세 센서 · I²C 또는 UART · 자세 100 Hz · 칩 전원 2.4–3.6 V":
    "9-axis attitude sensor · I²C or UART · attitude at 100 Hz · 2.4–3.6 V at the chip",
  "플래시 메모리 16 MB · SPI · 전원 2.7–3.6 V":
    "16 MB flash memory · SPI · 2.7–3.6 V supply",
  "FRAM 32 KB · I²C · 전원 2.7–5.5 V": "32 KB FRAM · I²C · 2.7–5.5 V supply",

  // features/rocket/McuFirmware.tsx
  "연결 안 함": "Not connected",
  "GPS 포트": "GPS port",
  "GPS 속도 (baud)": "GPS speed (baud)",
  "GPS 모델": "GPS model",
  "무선 모듈 포트": "Radio port",
  "무선 모듈 모델": "Radio model",
  "무선 모듈 속도 (baud)": "Radio speed (baud)",
  "무선 모듈 M0 핀": "Radio M0 pin",
  "무선 모듈 SET 핀": "Radio SET pin",
  "무선 모듈 M1 핀": "Radio M1 pin",
  "무선 모듈 AUX 핀": "Radio AUX pin",
  "EBIMU 포트": "EBIMU port",
  "EBIMU 속도 (baud)": "EBIMU speed (baud)",
  "EBIMU에 저장한 설정": "Settings saved in the EBIMU",
  "I²C FRAM 주소": "I²C FRAM address",
  "배터리 측정 핀": "Battery sense pins",
  "배터리 전압 (V)": "Battery voltage (V)",
  "분압비 (배터리 ÷ 핀)": "Divider ratio (battery ÷ pin)",
  "MCU 펌웨어 시험": "MCU firmware test",
  "모두 시험": "Test all",
  "MCU마다 코드 폴더를 지정하면, 그 코드를 이 PC에서 실행해 현재 로켓의 비행에서 언제 낙하산을 펴는지 확인합니다. 코드는 PC 밖으로 보내지 않으며 보드에 업로드하지 않습니다.":
    "Choose a code folder for each MCU. UARC runs that code on this PC and shows when it opens the parachute in the current rocket's flight. The code never leaves this PC and is not uploaded to a board.",
  "코드를 실행하려면 C++ 컴파일러가 필요합니다. 터미널에서 아래 명령으로 설치하세요.":
    "Running the code needs a C++ compiler. Install one with this command in a terminal.",
  "다시 확인": "Check again",
  보드: "Board",
  "코드 폴더 없음": "No code folder",
  "클럽 비행 코드": "Club flight code",
  "Arduino 스케치": "Arduino sketch",
  "폴더 변경": "Change folder",
  "코드 폴더 선택": "Choose code folder",
  "핀 번호를 숫자로 입력하세요. 예: 40, 39":
    "Enter pin numbers, for example 40, 39.",
  "사출 핀": "Deploy pins",
  "사출할 때 전압": "Level when deploying",
  "무장 스위치 핀": "Arming switch pin",
  "무장했을 때 전압": "Level when armed",
  "발사 감지선 핀": "Launch wire pin",
  "발사 후 전압": "Level after launch",
  "센서 방향 · 합격 기준": "Sensor direction · pass limits",
  "로켓 앞쪽을 향한 IMU 축": "IMU axis toward the nose",
  "최고점 기준 가장 이른 사출 (s)": "Earliest deploy from the peak (s)",
  "최고점 기준 가장 늦은 사출 (s)": "Latest deploy from the peak (s)",
  "시험하지 못함": "Could not test",
  "{0} · {1}/{2}건 통과": "{0} · {1}/{2} passed",
  통과: "Passed",
  미통과: "Failed",
  " · 기본 비행 사출 최고점 {0} s": " · nominal deploy {0} s from the peak",
  "기본 비행의 Serial 출력": "Serial output of the nominal flight",
  "보고서 열기": "Open report",
  "{0}에 시험한 결과입니다. 로켓이나 코드를 바꾸면 다시 시험하세요.":
    "Tested at {0}. Test again after changing the rocket or the code.",
  "시험 중 · {0}번째 {1}": "Testing · {0}. {1}",
  "PC용으로 컴파일하는 중…": "Compiling for the PC…",
  "시험 취소": "Cancel test",
  "시험 실행": "Run test",
  "목록에서 삭제": "Remove from list",
  회로도: "schematic",
  "회로도 {0}": "schematic {0}",
  "추가할 보드": "Board to add",
  "MCU 추가": "Add MCU",

  // features/rocket/InstallProgress.tsx
  "설치 취소": "Cancel installation",
  "STEP 변환기가 없으면 처음 한 번 Open CASCADE(50~70 MB)를 자동으로 내려받아 앱 데이터 폴더에 설치합니다.":
    "If the STEP converter is missing, UARC downloads Open CASCADE (50–70 MB) once and installs it in the app data folder.",

  // features/rocket/useDesignImport.ts
  "파일을 읽는 동안 설계가 바뀌었습니다. 다시 선택하세요.":
    "The design changed while the file was being read. Choose it again.",

  // features/environment/TerrainMap.tsx & cesiumScene.ts · ground station
  지상국: "Ground station",
  "지상국 위치 선택": "Pick ground station",
  "지표면을 클릭하면 지상국 위치로 지정합니다. 취소: Esc.":
    "Click the ground to place the ground station. Cancel: Esc.",

  // features/rocket/CircuitImport.tsx · ground station
  "지상국 회로도": "Ground station schematic",
  "지상국의 KiCad 회로도·넷리스트, TEL, 핀맵 CSV를 읽어 보드와 무선 모듈을 찾습니다.":
    "Reads the ground station's KiCad schematic or netlist, TEL or pin map CSV and finds its board and radios.",
  "지상국 회로 연결 해제": "Disconnect the ground station schematic",

  // features/rocket/GroundPlace.tsx
  "지상국 추가": "Add ground station",
  "지상국의 위치, 회로, 코드를 넣으면 로켓 코드와 함께 실행해 비행 중 통신이 되는지 확인합니다.":
    "Give the ground station a place, a circuit and code, and UARC runs it together with the rocket's code to check the link in flight.",
  "지상국 위치·회로 삭제": "Delete place and circuit",
  "위치 입력 방법": "Enter the place as",
  "발사점에서 거리·방향": "Distance and bearing from the launch point",
  "위도·경도": "Latitude and longitude",
  "발사점에서 거리": "Distance from the launch point",
  "방향 · 북 0, 동 90": "Bearing · north 0, east 90",
  "발사점에서 {0} m, 북쪽 기준 {1}°":
    "{0} m from the launch point, bearing {1}°",
  "지도의 ‘지상국 위치 선택’으로도 정할 수 있습니다.":
    "You can also use ‘Pick ground station’ on the map.",
  "지상국이 발사점에서 {0} km 떨어져 있습니다. 발사장을 바꿨다면 지상국 위치도 다시 정하세요.":
    "The ground station is {0} km from the launch point. If you changed the launch site, place the ground station again.",
  "안테나 · 고도": "Antenna · elevation",
  "발사장과 같은 고도": "Same elevation as the launch site",
  "지상국 고도": "Ground station elevation",
  "안테나 높이": "Antenna height",
  "안테나 이득": "Antenna gain",
  "여유 손실": "Extra loss",
  "여유 손실은 안테나 방향, 케이블, 동체 때문에 약해지는 양을 어림한 값입니다. 측정한 값이 있으면 바꾸세요. 지형에 가리는 손실은 계산하지 않습니다.":
    "The extra loss is a guess for antenna direction, cables and the airframe. Replace it if you have measured one. Loss behind terrain is not calculated.",

  // features/rocket/McuFirmware.tsx · ground station
  "지상국의 Serial 출력": "Serial output of the ground station",
  "통신할 로켓 MCU": "Rocket MCU to talk to",
  선택하세요: "Choose one",
  "핀 · 무선 연결": "Pins · radios",
  "추가할 지상국 보드": "Ground station board to add",
  "지상국 MCU 추가": "Add ground station MCU",

  // features/rocket/McuPins.tsx
  "첫 낙하산 사출 핀": "First parachute pins",
  "주 낙하산 사출 핀": "Main parachute pins",
  "주 낙하산 고도 허용 오차 (m)": "Main parachute height tolerance (m)",
  "무선 모듈 연결 추가": "Connect a radio",

  // features/rocket/RadioFields.tsx
  "이 보드의 WiFi MAC 주소": "WiFi MAC address of this board",
  "MAC 주소를 24:0A:C4:12:34:56처럼 입력하세요.":
    "Enter a MAC address like 24:0A:C4:12:34:56.",
  "실제 보드에서 WiFi.macAddress()로 확인한 값을 넣으세요. ESP-NOW는 상대 코드에 적은 MAC과 이 값이 같아야 통신합니다. 비워 두면 {0} 주소를 씁니다.":
    "Enter what WiFi.macAddress() prints on the real board. ESP-NOW only works when the other side's code names this MAC. Empty uses {0}.",
  "{0} (16진수)": "{0} (hexadecimal)",
  "{0}~{1} 사이로 입력하세요.": "Enter a value from {0} to {1}.",
  "핀 번호 하나를 숫자로 입력하세요.": "Enter one pin number.",
  "16진수 16자리로 입력하세요.": "Enter 16 hexadecimal digits.",
  "무선 모듈 · Serial{0}": "Radio · Serial{0}",
  "주파수 (kHz)": "Frequency (kHz)",
  채널: "Channel",
  "네트워크 ID": "Network ID",
  "전파 속도 (bps)": "Air rate (bps)",
  "이 모듈의 짧은 주소 MY": "Short address MY of this module",
  "이 모듈의 주소": "Address of this module",
  "암호 키": "Key",
  "전송 방식": "Transmission",
  "그대로 전송": "Transparent",
  "앞 3바이트로 주소·채널 지정": "First 3 bytes name address and channel",
  "이 모듈의 주소 SH+SL": "Address SH+SL of this module",
  "보낼 주소 DH+DL": "Destination DH+DL",
  "동작 방식 AP": "Mode AP",
  "0 · 그대로 전송": "0 · transparent",
  "1 · API 프레임": "1 · API frames",
  "2 · API 프레임, 이스케이프": "2 · API frames, escaped",
  "받은 데이터 형식 AO": "Received frame type AO",
  "주소는 모듈 뒷면이나 XCTU에서 확인하세요. DH+DL에 상대 모듈의 SH+SL을 넣거나, 모두에게 보내려면 FFFF를 넣으세요. MY가 FFFE이면 받는 쪽에 SH+SL이, 아니면 MY가 보낸 주소로 보입니다.":
    "Read the address on the back of the module or in XCTU. Set DH+DL to the SH+SL of the other module, or to FFFF for all of them. With MY at FFFE the receiver sees SH+SL as the sender, otherwise MY.",
  "무선 모듈 연결 삭제": "Disconnect this radio",
  "SPI 플래시 CS 핀": "SPI flash CS pin",
  "SPI로 연결한 센서": "Sensors on SPI",
  "IMU CS 핀": "IMU CS pin",
  "BMI088 자이로 CS 핀": "BMI088 gyroscope CS pin",
  "기압계 CS 핀": "Barometer CS pin",
  "비워 두면 I²C로 연결합니다. 센서 모델은 센서 설정에서 고르세요.":
    "Empty means I²C. Choose the sensor models in the sensor settings.",
  "WiFi로 웹페이지 열기": "Open a web page over WiFi",
  "BLE로 연결": "Connect over BLE",
  "블루투스 시리얼로 연결": "Connect over Bluetooth serial",
  "가상 휴대폰": "Virtual phone",
  "열 웹페이지 주소": "Page to open",
  "/data처럼 /로 시작하는 주소를 입력하세요.":
    "Enter an address that starts with /, such as /data.",
  "연결한 뒤 보낼 글자": "Text to send once connected",
  "보내지 않음": "Nothing",
  "보드 옆 100 m 안에 있는 휴대폰이 코드의 웹페이지나 블루투스에 접속합니다. 주고받은 내용은 시리얼 출력에 [UARC] phone으로 표시됩니다.":
    "A phone within 100 m of the board uses the web page or Bluetooth of the code. The serial output shows what they exchange after [UARC] phone.",
  "무선 모듈 · SPI": "Radio · SPI",
  "무선 칩 {0} 핀": "Radio chip {0} pin",
  "네트워크 역할 CE": "Network role CE",
  "0 · 참여": "0 · Join",
  "1 · 코디네이터 (네트워크 생성)": "1 · Coordinator (form the network)",
  "코드에 적은 핀 번호를 넣으세요. 주파수, 확산 계수 같은 설정은 코드가 켜질 때마다 칩에 직접 쓰므로 여기에 넣지 않습니다.":
    "Enter the pin numbers of your code. Settings such as the frequency and spreading factor are not here, because the code writes them to the chip at every start.",
  "한쪽 모듈만 코디네이터로 두고 PAN ID와 암호 키를 같게 맞추세요. PAN ID 0은 아무 네트워크에나 참여합니다. DH+DL이 0이면 코디네이터에게 보냅니다.":
    "Make one module the coordinator and give both the same PAN ID and key. PAN ID 0 joins any network. DH+DL of 0 sends to the coordinator.",

  // Multi-stage & tether separation
  "탄성 쇼크코드": "Elastic shock cord",
  "튜블러 나일론 웨빙": "Tubular nylon webbing",
  "케블라 · HMPE 코드": "Kevlar · HMPE cord",
  "각 단에는 동체 또는 공력면이 하나 이상 필요합니다. 같은 단에 다른 외형 부품을 배치한 뒤 삭제하세요.":
    "Each stage requires at least one body tube or aerodynamic surface. Place another airframe part in this stage before deleting.",
  "{0}: 분리 후 상단 안정 여유를 계산할 수 없습니다.":
    "{0}: cannot calculate upper-stage stability margin after separation.",
  "{0}: 분리 후 상단이 불안정합니다 (최소 여유 {1} cal).":
    "{0}: upper stage is unstable after separation (minimum margin {1} cal).",
  "{0}: 분리 후 상단 안정 여유가 1 cal보다 작습니다 (최소 {1} cal).":
    "{0}: upper-stage stability margin after separation is below 1 cal (minimum {1} cal).",
  "{0} 안정 여유": "{0} stability margin",
  "{0}단": "Stage {0}",
  "⇶ 다단 · 분리 · 연결줄": "⇶ Multi-stage · separation · tether",
  "소속 단": "Assigned stage",
  "{0} → {1} 분리 설정": "{0} → {1} separation settings",
  "분리 트리거": "Separation trigger",
  "모터 연소 종료 (burnout)": "Motor burnout",
  "발사 후 경과 시각 (s)": "Elapsed time after launch (s)",
  "최고점 도달 (apogee)": "Apogee",
  "분리 기준 시각": "Separation time",
  "분리 기준 하강 고도": "Separation descent altitude",
  "분리 지연 시간": "Separation delay",
  "분리 임펄스 · 스프링·화약": "Separation impulse · spring / charge",
  "분리 후에도 줄(쇼크코드·테더)로 연결 유지":
    "Keep connected by a tether / shock cord after separation",
  "연결줄 물성 · 파단 조건": "Tether properties · rupture limits",
  "줄 자연 길이": "Unstretched tether length",
  "축 방향 강성 k": "Axial stiffness k",
  "감쇠비 ζ (0~2)": "Damping ratio ζ (0–2)",
  "하단 부착 위치 · 기체 좌표": "Lower attachment station · rocket frame",
  "상단 부착 위치 · 기체 좌표": "Upper attachment station · rocket frame",
  "조립 상태 부착점 간격 {0} m · 여유 길이 {1} m · 500 N 하중 시 신장 {2} m":
    "Assembled span {0} m · slack margin {1} m · stretch at 500 N: {2} m",
  "줄 파단 하중 지정 (안전율·파단 판정)":
    "Specify tether breaking load (safety factor & rupture check)",
  "파단 하중": "Breaking load",
  "파단 하중 초과 시 줄 끊어짐 적용 (끄면 최대 과하중만 기록)":
    "Sever tether when breaking load is exceeded (off records peak overload only)",
  "{0} 상단 추진 · 점화": "{0} upper propulsion · ignition",
  "상단 모터 종류": "Upper motor type",
  "모터 없음 · 무추진 분리체": "No motor · unpowered separated section",
  "분리 후 점화 지연": "Ignition delay after separation",
  "기울기 초과 시 상단 점화 차단 (안전 게이트)":
    "Inhibit upper ignition if tilt exceeds limit (safety gate)",
  "점화 허용 최대 기울기": "Maximum tilt for ignition",
  "상단 모터 장착 위치": "Upper motor mounting position",
  "상단 추진 탭": "Upper propulsion tabs",
  "다단 · 분리 · 연결줄": "Multi-stage · separation · tether",
  "현재는 단일 단 로켓입니다. 2단~4단 추진 로켓이나, 대회 규정에 따라 분리 후에도 줄(쇼크코드·테더)로 연결된 상태로 하강하는 다중 분리 기체를 시뮬레이션할 수 있습니다.":
    "Currently a single-stage rocket. Enable this to simulate 2- to 4-stage rockets or multi-section vehicles that remain connected by a tether/shock cord after separation under competition rules.",
  "1단 · 하단": "Stage 1 · Booster",
  "2단 · 상단": "Stage 2 · Sustainer",
  "1단 부스터 동체": "Stage 1 booster tube",
  "2단 분리 설정 시작": "Enable 2-stage separation",
  "1단(하단)부터 최상단 순서입니다. 각 부품의 소속 단은 왼쪽 부품 목록의 속성 화면에서 바꿀 수 있으며, 각 단에는 최소 하나 이상의 동체 또는 공력면이 포함되어야 합니다.":
    "Ordered from Stage 1 (bottom) to the uppermost stage. Assign each part's stage in its component properties; every stage requires at least one body tube or aerodynamic surface.",
  "{0}단 · 상단": "Stage {0} · Upper",
  "{0}단 동체": "Stage {0} tube",
  "상단 추가 (최대 4단)": "Add upper stage (up to 4)",
  "단일 단으로 되돌리기": "Revert to single stage",
  "단 이름": "Stage name",
  "소속 부품 {0}개: {1}": "{0} assigned parts: {1}",
  "단 기체 질량 {0} kg · CG {1} m": "Stage airframe mass {0} kg · CG {1} m",
  "정안정 여유": "Static margin",
  "1단 모터는 왼쪽 [◈ 모터 · 추진제] 메뉴에서 편집합니다.":
    "Edit the 1st-stage motor in [◈ Motor · propellant] on the left.",
  "1단 모터 열기": "Open 1st-stage motor",
  "이 단 삭제 (부품은 인접 단으로 이동)":
    "Remove this stage (parts move to adjacent stage)",
  "다단 · 연결줄 시뮬레이션 결과": "Multi-stage · tether simulation results",
  "연결줄 장력 · 신장 요약": "Tether tension · stretch summary",
  "줄 장력 CSV 내보내기": "Export tether tension CSV",
  "경고: {0} s에 파단 하중 ({1} N)에 도달해 연결줄이 끊어졌습니다. 이후 두 기체는 독립 자유 비행했습니다.":
    "Warning: the tether ruptured at {0} s upon reaching its breaking load ({1} N). Both bodies flew independently afterward.",
  "경고: 최대 장력이 파단 하중을 초과했습니다 (안전율 {0}×). 더 강한 줄이나 긴 완충 길이를 검토하세요.":
    "Warning: peak tension exceeded the breaking load (safety factor {0}×). Consider a stronger or longer shock cord.",
  "최대 장력": "Peak tension",
  "최대 장력 시각": "Peak tension time",
  "최초 팽팽해짐": "First taut time",
  "팽팽해진 횟수": "Taut count",
  "{0}회": "{0} times",
  "최대 스내치 속도": "Peak snatch speed",
  "최대 신장량 · 변형률": "Max elongation · strain",
  "최대 부착점 거리": "Max attachment distance",
  "총 장력 임펄스": "Total tension impulse",
  안전율: "Safety factor",
  "단별 비행 · 착륙 요약": "Per-stage flight · landing summary",
  "단별 궤적 CSV 내보내기": "Export stage trajectories CSV",
  "단별 분리·추진·고도·착륙 결과":
    "Per-stage separation, propulsion, altitude and landing results",
  단: "Stage",
  "분리 시각 · 고도": "Separation time · altitude",
  "점화 · 연소 종료": "Ignition · burnout",
  "최고 고도 AGL": "Apogee AGL",
  "착륙 거리 · 속도": "Landing distance · speed",
  미분리: "Not separated",
  "기울기 초과 차단": "Inhibited (tilt)",
  미착륙: "Not landed",
  "{0}: 연소가 끝나기 전에 낙하산이 펼쳐집니다. 분리·점화·전개 조건을 확인하세요.":
    "{0}: a parachute opens before burnout. Check the separation, ignition and deployment settings.",
  "{0} 점화": "{0} ignition",
  "{0} 연소 종료": "{0} burnout",
  "{0} 분리": "{0} separation",
  "{0} 팽팽해짐": "{0} taut",
  "{0} 최대 장력": "{0} peak tension",
  "{0} 파단": "{0} rupture",
  "줄 장력": "Tether tension",
  "줄 끝단 거리": "Tether distance",
  "줄 신장량": "Tether elongation",
  "줄 신장 속도": "Tether extension rate",
  "줄 장력 · {0}": "Tether tension · {0}",
  "줄 끝단 거리 · {0}": "Tether distance · {0}",
  "{0} 예측 착륙": "{0} predicted landing",
  "분리 방식": "Separation method",
  "분리 임펄스 직접 입력": "Enter the separation impulse",
  "화약 사출 (전단핀 · 가스 압력)":
    "Ejection charge (shear pins · gas pressure)",
  "화약 사출": "Ejection charge",
  "예상 최대 압력 {0} kPa · 미는 힘 {1} N · 버티는 힘 {2} N · 여유 {3}":
    "Estimated peak pressure {0} kPa · push {1} N · holding force {2} N · margin {3}",
  "누설과 공기력을 뺀 어림값입니다. 핀 강도 기본값은 2-56 나일론 나사, 가스 에너지 기본값은 흔히 쓰는 사출 계산기의 값입니다. 실제 화약은 최대 40%쯤 더 셀 수 있으니 줄과 기체 하중은 300000 J/kg으로도 확인하고, 화약량은 반드시 지상 시험으로 정하세요.":
    "This estimate leaves out leaks and air loads. The default pin strength is for a 2-56 nylon screw, and the default gas energy is the value of common charge calculators. Real powder can be up to about 40% stronger, so also check cord and airframe loads with 300000 J/kg, and always settle the charge with a ground test.",
  "미는 힘이 기체 축에서 벗어난 거리":
    "Distance of the push from the body axis",
  "분리 힘 표준편차": "Separation strength standard deviation",
  "화약 질량": "Powder mass",
  "사출실 안지름": "Bay inside diameter",
  "사출실 빈 공간 길이": "Free length of the bay",
  "빠져나와야 할 결합부 길이": "Coupler length to slide out",
  "전단핀 개수": "Number of shear pins",
  "핀 1개 전단 강도": "Shear strength per pin",
  "결합부 마찰력": "Coupler friction",
  "가스가 새는 면적": "Leak area",
  "화약 연소 시간": "Powder burn time",
  "화약 가스 에너지 (R·T)": "Powder gas energy (R·T)",
  "분리 힘 표준편차는 분리 임펄스나 화약 가스 에너지를 단마다 따로 바꿉니다. 화약이 약해 핀이 끊어지지 않은 표본은 분리 실패로 셉니다.":
    "The separation strength deviation varies the separation impulse or the powder gas energy of each joint independently. Trials whose charge cannot shear the pins count as failed separations.",
  "단별 착륙 분포 (m)": "Landing spread by stage (m)",
  "착륙 표본": "Landed trials",
  "중심 동쪽 · 북쪽": "Center east · north",
  "반경 50% · 90% · 95%": "Radius 50% · 90% · 95%",
  "{0}회 중 {1}회는 {2}이(가) 분리되지 않아 위쪽 단과 함께 떨어졌습니다.":
    "In {1} of {0} trials, {2} did not separate and fell together with the stage above.",
  "그림과 통계에 표시할 단": "Stage shown in the plot and statistics",
  "분리 결과": "Separation",
  "경고: 화약이 약해 전단핀이 끊어지지 않았습니다. 단이 붙은 채로 비행했고 상단 모터도 점화되지 않았습니다.":
    "Warning: the charge was too weak to shear the pins. The stages stayed joined and the upper motor was not ignited.",
  "경고: 핀은 끊어졌지만 결합부가 끝까지 빠지지 않았습니다. 단이 붙은 채로 비행했고 상단 모터도 점화되지 않았습니다.":
    "Warning: the pins sheared but the coupler did not slide all the way out. The stages stayed joined and the upper motor was not ignited.",
  "주의: 분리 {0} s 뒤 두 단이 결합 상태보다 가까워집니다. 부딪힐 수 있으니 분리 힘이나 점화 지연을 확인하세요.":
    "Caution: {0} s after separation the two stages are closer than when they were joined. They may collide, so check the separation strength and ignition delay.",
  "분리 명령 시각": "Separation command",
  "벌어지는 속도": "Parting speed",
  "분리 임펄스": "Separation impulse",
  "공기력·추력이 벌리는 힘": "Opening force from air and thrust",
  "최대 압력": "Peak pressure",
  "핀·마찰 대비 여유": "Margin over pins and friction",
  "빠지는 데 걸린 시간": "Time to slide out",
};
