"""Small standalone bench report. Full-resolution samples stay in the CSV."""

from html import escape

from .boards import BOARDS


def _chart(rows, keys, unit, *, deadline=None):
    start, end = rows[0]["time_s"], rows[-1]["time_s"]
    span = (end - start) or 1.0
    values = [float(row[key]) for row in rows for key in keys]
    low, high = min(0, min(values)), max(max(values), deadline or 1)

    def x(t):
        return 66 + 870 * (t - start) / span

    def y(value):
        return 190 - 164 * (value - low) / (high - low)

    def horizontal(value):
        return (
            f'<path stroke="#d8e1e6" d="M66 {y(value)}H936"/>'
            f'<text x="56" y="{y(value) + 4}" text-anchor="end">{value:,.1f}</text>'
        )

    parts = [
        f'<svg viewBox="0 0 960 225" role="img" aria-label="{unit}">',
        f'<text x="12" y="12">{unit}</text>',
    ]
    parts.extend(horizontal(low + (high - low) * index / 4) for index in range(5))
    for index in range(7):
        t = start + (end - start) * index / 6
        parts.append(f'<text x="{x(t)}" y="216" text-anchor="middle">{t:.2f}s</text>')
    for key, color in zip(keys, ("#126e80", "#c87a00", "#7144a4"), strict=False):
        # Keep local extrema so a narrow deadline violation remains visible.
        step = max(1, len(rows) // 900)
        points = []
        for i in range(0, len(rows), step):
            chunk = rows[i : i + step]
            pair = (
                [chunk[0]]
                if step == 1
                else [f(chunk, key=lambda r: r[key]) for f in (min, max)]
            )
            for row in sorted(pair, key=lambda r: r["seq"]):
                points.append(f"{x(row['time_s']):.2f},{y(row[key]):.2f}")
        parts.append(
            f'<polyline points="{" ".join(points)}" stroke="{color}" fill="none" stroke-width="1.8"/>'
        )
    if deadline:
        parts.append(
            f'<path d="M66 {y(deadline)}H936" stroke="#b5382c" stroke-dasharray="6 4"/>'
        )
    else:
        command = next((r for r in rows if r.get("commands")), None)
        if command:
            cx = x(command["time_s"])
            parts.append(
                f'<path d="M{cx} 25V190" stroke="#b5382c" stroke-dasharray="6 4"/>'
            )
    return "".join(parts) + "</svg>"


def render_report(result: dict, rows: list[dict]) -> str:
    timing, flight = result["timing"], result["flight"]
    sensors = result["diagnostics"]
    radio = ""
    if "radio" in result:
        link = result["radio"]
        radio = f'<section><h2>무선 텔레메트리</h2><p>{escape(link["settings"]["kind"])} · {link["records"]:,}개 기록</p><a href="radio.html">통신 결과와 오류 확인</a></section>'
    realtime = timing["deadline_misses"] is not None
    title = "제어 주기 검증" if realtime else "제어 로직 검증"
    verdict = "통과" if result["passed"] else "미통과"
    color = "#126e80" if result["passed"] else "#b5382c"
    target = (
        "PC에서 실행한 펌웨어"
        if result["target"] == "native"
        else f"{BOARDS[result['target'].removesuffix('-usb')].label} USB 시험 보드"
    )
    interlock = "가상 ARM 꺼짐" if result["scenario"] == "unarmed" else "가상 ARM 켜짐"
    reason = {
        "launch_timer": "타이머",
        "velocity_apogee": "수직 속도",
        "none": "없음",
    }.get(result["command_reason"], result["command_reason"])
    states = "".join(
        f"<li>{s['state']}<br><small>{s['time_s']:.3f} s</small></li>"
        for s in result["states"]
    )
    issues = {
        "one_release_or_inhibited": "명령 횟수 불일치",
        "virtual_interlock": "초기 상태 불일치",
        "no_early_command": "대기 중 명령 발생",
        "feedback_applied": "회수 명령과 궤적 불일치",
        "complete_flight": "비행 미완료",
        "imu_healthy_throughout": "IMU 정상 표시 누락",
        "barometer_healthy_throughout": "기압계 정상 표시 누락",
        "all_responses_within_period": "5 ms 초과",
    }
    negatives = " · ".join(
        issues[k] for k, passed in result["checks"].items() if not passed
    )
    instruments = ""
    if "assessment" in result:
        record = result["assessment"]
        negatives = " · ".join(
            key for key, passed in record["checks"].items() if not passed
        )
        label = "원본" if result["variant"] == "original" else "수정 후보"
        target = f"PC 전용 {label} · {escape(record['name'])} · 임시 시험 기준"
        if pair := record.get("flight_sensors"):
            instruments = f"<p>가상 I²C · {escape(pair['motion'])} · {escape(pair['pressure'])}</p>"
        diag = result["diagnostics"]
        if diag.get("post_impact_ticks"):
            landed = next(
                (s["time_s"] for s in result["states"] if s["state"] == "LANDED"), None
            )
            arrival = f"{landed:.3f} s" if landed is not None else "미도달"
            instruments += (
                f"<p>지면 접촉 {diag['touchdown_s']:.3f} s · 펌웨어 착륙 판정 {arrival} · "
                f"접지 후 정지 입력 {diag['post_impact_ticks']}주기</p>"
            )
        if record.get("draw"):
            interlock += " · 환경과 기체 표본은 검증 결과 JSON의 draw 참조"
    duration = result["command_time_s"]
    diff = result["command_minus_apogee_s"]
    command = f"{duration:.3f} s" if duration is not None else "없음"
    offset = f"{diff * 1000:+.1f} ms" if diff is not None else "해당 없음"
    response = ""
    if realtime:
        response = f"""
        <section><h2>주기 시작 예정 시각부터 응답 확인까지</h2>
        <p>5 ms 초과 <b>{timing["deadline_misses"]:,}회</b> · 99백분위 {timing["response_us"]["p99"] / 1000:.3f} ms
        · 최장 {timing["response_us"]["max"] / 1000:.3f} ms</p>
        {_chart(rows, ["response_us"], "µs", deadline=timing["period_us"])}
        <p>빨간 점선은 5,000 µs 마감선입니다. 물리 계산과 운영체제 대기, 통신 시간이 포함됩니다.</p></section>"""
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>UARC · {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0 auto;padding:32px 18px;max-width:1040px;
font:15px/1.65 system-ui,sans-serif;color:#18313c;background:#f1f5f6}}
h1,h2,p{{margin:0 0 10px}}h2{{font-size:18px}}h1 b{{color:{color}}}
section{{margin:18px 0;padding:22px;background:white;border:1px solid #dce5e8;border-radius:12px}}
ul{{display:flex;flex-wrap:wrap;gap:24px;list-style:none;padding:0;margin:14px 0}}
li b{{display:block;font-size:22px;font-variant-numeric:tabular-nums}}
small,p,text{{color:#49616e;fill:#49616e}}text{{font-size:13px}}
svg{{width:100%}}a{{color:#126e80}}code{{overflow-wrap:anywhere}}</style>
<header><small>UARC / AVIONICS &nbsp; · &nbsp; {target} &nbsp; · &nbsp; 200 Hz</small>
<h1>{title} <b>{verdict}</b></h1>
<p>{escape(flight["name"])} · 가상 입력 및 출력 · {interlock} · {timing["cycles"]:,}주기</p>
{instruments}<p>{escape(negatives)}</p></header>
<section><h2>가상 회수 명령</h2>
<ul><li>명령 시각<b>{command}</b></li><li>판정 근거<b>{escape(reason)}</b></li>
<li>명령 시각 − 최고점<b>{offset}</b></li><li>명령 횟수<b>{result["commands"]}</b></li></ul>
<ul>{states}</ul>
<p>청록색은 발사점 기준 고도, 주황색은 기압 고도, 보라색은 기록용 EKF 고도입니다. 빨간 점선은 회수 명령 시각입니다.</p>
{_chart(rows, ["height_agl_m", "height_m", "ekf_height_m"], "m")}
<p>비행 중 정상 표시가 꺼진 주기 수는 IMU {sensors["imu_unhealthy_ticks"]:,}회,
기압계 {sensors["barometer_unhealthy_ticks"]:,}회입니다. EKF 고도 오차(RMSE)는 {sensors["ekf_height_rmse_m"]:.2f} m입니다.</p>
<p>가속도계 입력이 ±{sensors.get("accel_limit_g", 16):.0f} g 범위를 벗어난 주기는 {sensors["accel_clipped_ticks"]:,}회,
자이로 입력이 ±2,000 °/s 범위를 벗어난 주기는 {sensors["gyro_clipped_ticks"]:,}회입니다.
이때 펌웨어에는 각 축의 측정 한계값을 적용했습니다.</p></section>
{response}
{radio}
<section><h2>실행 범위</h2>
<p>펌웨어 처리 최장 {timing["controller_us"]["max"]:,} µs · 통신 왕복 최장 {timing["round_trip_us"]["max"]:,.1f} µs
· 거부된 요청 {result["rejected_requests"]}회</p>
<p>처음 2초는 가상 지상 대기입니다. 펌웨어는 5 ms 간격의 모의 시계를 사용합니다.
실물 센서와 서보, 실제 탑재용 운영체제의 동작은 이 결과로 확인할 수 없습니다.</p>
<p><a href="control.csv">주기별 CSV</a> · <a href="report.json">검증 결과 JSON</a> · <a href="design.uarc">설계 파일</a></p>
<small>펌웨어 소스 <code>{escape(result["source_id"])}</code></small></section></html>"""


BOARD_NAMES = {
    "teensy41": "Teensy 4.1",
    "teensy40": "Teensy 4.0",
    "esp32s3": "ESP32-S3",
    "esp32": "ESP32",
    "pico": "RP2040",
}


def render_link_report(mcu, rocket, station, case, lines, result, rows) -> str:
    """The flight of a rocket and what its ground station heard of it."""
    verdict, color = ("통과", "#126e80") if case.passed else ("미통과", "#b5382c")
    air = result["air"]
    track = [
        {"seq": seq, "time_s": time, "distance_m": distance, "margin": margin}
        for seq, (time, distance, _, margin) in enumerate(air.down.track)
    ]
    charts = ""
    if len(track) > 1:
        charts = f"""<section><h2>로켓과 지상국의 거리</h2>{_chart(track, ["distance_m"], "m")}</section>
<section><h2>수신 한계까지 남은 신호</h2>{_chart(track, ["margin"], "dB")}
<p>0 dB보다 낮으면 전파가 닿지 않은 것으로 계산합니다.</p></section>"""
    items = "".join(f"<li>{escape(line)}</li>" for line in lines)
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>UARC · {escape(mcu.name)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0 auto;padding:32px 18px;max-width:1040px;
font:15px/1.65 system-ui,sans-serif;color:#18313c;background:#f1f5f6}}
h1,h2,p{{margin:0 0 10px}}h2{{font-size:18px}}h1 b{{color:{color}}}
section{{margin:18px 0;padding:22px;background:white;border:1px solid #dce5e8;border-radius:12px}}
small,p,text{{color:#49616e;fill:#49616e}}text{{font-size:13px}}svg{{width:100%}}a{{color:#126e80}}</style>
<header><small>UARC / AVIONICS · 지상국 {BOARD_NAMES[mcu.board]} · 로켓 {BOARD_NAMES[rocket.board]}</small>
<h1>{escape(mcu.name)} <b>{verdict}</b></h1>
<p>{escape(rocket.name)}의 비행 {rows[-1]["time_s"]:.0f}초 동안 두 코드를 함께 실행했습니다.
지상국은 발사대에서 동쪽 {air.east:.0f} m, 북쪽 {air.north:.0f} m에 있습니다.</p></header>
<section><h2>통신 결과</h2><p>{escape(" · ".join(case.issues))}</p><ul>{items}</ul>
<p><a href="radio.csv">전송별 거리와 신호 CSV</a> · <a href="link.serial.txt">지상국 Serial 출력</a>
· <a href="rocket.serial.txt">로켓 Serial 출력</a> · <a href="link.csv">비행 주기별 CSV</a></p></section>
{charts}
<section><h2>실행 범위</h2>
<p>신호 세기는 자유 공간 손실과 지면 반사 손실 중 큰 값에서 지상국 안테나 이득 {station.antenna_gain_dbi:.0f} dBi를 빼고
여유 손실 {station.loss_db:.0f} dB를 더해 계산했습니다. 지형과 건물에 가리는 경우, 로켓 자세에 따른 안테나 방향,
다른 전파의 간섭은 계산하지 않았습니다. 실제 통신 거리는 현장에서 확인하세요.</p></section></html>"""


def render_sketch_report(mcu, records, source_id, sensors) -> str:
    """One page for all cases of a sketch, with links to every sample."""
    from .sketch import PAD_CASES, describe_modules

    board = BOARD_NAMES[mcu.board]
    passed = all(case.passed for case, _, _ in records)
    verdict, color = ("통과", "#126e80") if passed else ("미통과", "#b5382c")
    sections = ""
    for case, result, rows in records:
        fired = result["command_time_s"]
        facts = [f"사출 신호 {'없음' if fired is None else f'{fired:.3f} s'}"]
        if case.offset_s is not None:
            facts.append(f"최고점 대비 {case.offset_s:+.2f} s")
        if case.main_height_m is not None:
            facts.append(f"주 낙하산 신호 고도 {case.main_height_m:.0f} m")
        if result["rebooted_s"] is not None:
            facts.append(f"전원이 끊긴 시각 {result['rebooted_s']:.2f} s")
        if result["restarts"]:
            facts.append(f"스스로 다시 시작 {result['restarts']}번")
        if result["tasks"] > 1:
            facts.append(f"FreeRTOS 작업 {result['tasks']}개")
        if rows[-1]["fired_pins"]:
            pins = [
                str(pin)
                for index, pin in enumerate([*mcu.deploy_pins, *mcu.main_pins])
                if rows[-1]["fired_pins"] >> index & 1
            ]
            facts.append(f"작동한 핀 {', '.join(pins)}")
        facts.append(f"센서 읽기 {rows[-1]['bus_reads']:,}회")
        if rows[-1]["bus_nacks"]:
            facts.append(
                f"응답 없는 I²C 주소 0x{rows[-1]['nack_address']:02X} 등 {rows[-1]['bus_nacks']:,}회"
            )
        facts.append(f"loop() {rows[-1]['loops']:,}회")
        if case.name == "nominal":
            facts += describe_modules(result["modules"], mcu)
        chart = "" if case.name in PAD_CASES else _chart(rows, ["height_agl_m"], "m")
        state = "통과" if case.passed else "미통과"
        sections += f"""<section><h2>{escape(case.label)} <b class="{"ok" if case.passed else "bad"}">{state}</b></h2>
<p>{escape(" · ".join(case.issues))}</p><p>{escape(" · ".join(facts))}</p>{chart}
<p><a href="{case.name}.csv">주기별 CSV</a> · <a href="{case.name}.serial.txt">Serial 출력</a></p></section>"""
    pair = " · ".join(
        item.preset_id or "사용자 설정"
        for item in (sensors.accelerometer, sensors.barometer)
    )
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>UARC · {escape(mcu.name)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0 auto;padding:32px 18px;max-width:1040px;
font:15px/1.65 system-ui,sans-serif;color:#18313c;background:#f1f5f6}}
h1,h2,p{{margin:0 0 10px}}h2{{font-size:18px}}h1 b{{color:{color}}}
section{{margin:18px 0;padding:22px;background:white;border:1px solid #dce5e8;border-radius:12px}}
small,p,text{{color:#49616e;fill:#49616e}}text{{font-size:13px}}.ok{{color:#126e80}}.bad{{color:#b5382c}}
svg{{width:100%}}a{{color:#126e80}}code{{overflow-wrap:anywhere}}</style>
<header><small>UARC / AVIONICS · PC 가상 {board} · 가상 센서 {escape(pair)}</small>
<h1>{escape(mcu.name)} <b>{verdict}</b></h1>
<p>사출 핀 {", ".join(map(str, mcu.deploy_pins))} · 허용 시각 최고점 대비 {mcu.earliest_s:+.1f} ~ {mcu.latest_s:+.1f} s</p></header>
{sections}
<section><h2>실행 범위</h2>
<p>0 s가 발사 시점이고 그 전 10초는 발사대 대기입니다. 스케치를 PC용으로 컴파일해 가상 핀과 센서에 연결했습니다. 사출 신호가 10 ms 동안 이어지면 낙하산을 펼쳤습니다. 전원이 끊기면 0.3초 뒤에 setup()부터 다시 실행하며, 플래시와 SD 카드, FRAM의 내용은 남깁니다.
최고점 전에 신호가 나오면 그때 속도로 남은 상승 시간을 계산해 비교합니다.</p>
<p>GPS, 무선 모듈, EBIMU, FRAM과 배터리 전압은 지정했을 때만 연결했습니다. EBIMU의 자세에는 오차를 넣지 않았습니다. 보드의 처리 속도, 전원과 실제 사출 장치는 시험하지 않았습니다. 배터리 핀이 아닌 아날로그 입력은 항상 중간값입니다. 전파가 지상국에 닿는지는 지상국 시험에서 확인합니다.</p>
<small>소스 <code>{escape(source_id)}</code></small></section></html>"""
