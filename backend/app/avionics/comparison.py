"""Standalone Korean report, with a drill-down to every original trace."""

import csv
import json
from collections import Counter
from html import escape

import numpy as np

GROUPS = {
    "flight": "200 Hz 폐루프 비행",
    "probe": "고정 입력과 재부팅",
    "fault": "센서 고장과 지연",
    "replay": "동일 입력 재생",
    "monte_carlo": "몬테카를로 폐루프 비행",
}

NAMES = {
    "nominal": "기본 비행",
    "short": "단축 비행",
    "unarmed": "비무장",
    "imu_gap": "IMU 갱신 중단",
    "baro_gap": "기압계 갱신 중단",
    "combined_gap": "두 센서 갱신 중단",
    "combined_loss": "두 센서 완전 상실",
    "baro_false_climb": "끝나지 않는 거짓 상승",
    "pwm_glitch": "외부 PWM 잡음",
    "wire_bounce": "발사 와이어 튐",
    "reset_climbing": "상승 중 재부팅",
    "reset_no_sensors": "재부팅 후 센서 없음",
    "wire_contact_in_flight": "비행 중 와이어 접촉",
    "imu_frozen": "IMU 값 고정",
    "baro_frozen": "기압계 값 고정",
    "sensor_lag": "센서 지연 100 ms",
    "saturation": "측정 한계 초과",
    "baro_filter": "기압 필터 가정",
    "imu_intermittent": "IMU 간헐 누락",
    "arm_bounce": "무장 신호 튐",
    "arm_removed": "무장 해제",
    "prearm_open": "준비 중 단선",
    "boot_safe_wire": "비무장 부팅 중 단선",
    "wire_glitch": "이탈 신호 한 주기 변화",
    "wire_reconnect": "이탈 신호 재연결",
    "pwm_safe": "비무장 외부 입력",
    "pwm_prelaunch": "발사 전 외부 입력",
    "pwm_repeat": "외부 입력 반복",
    "pwm_and_timer": "타이머와 외부 입력 동시 발생",
    "reset_after_command": "명령 수락 후 재부팅",
    "reset_in_flight": "비행 중 재부팅",
    "reset_safe": "비무장 재부팅",
    "record_corrupt": "저장 기록 변조",
    "record_truncate": "저장 기록 손실",
    "record_active_corrupt": "명령 이후 기록 손상과 재부팅",
    "reset_lost_write": "명령 이후 쓰기 실패와 재부팅",
    "watchdog_logger": "기록 태스크 정지",
    "watchdog_web": "웹 태스크 정지",
    "low_force": "저가속 구간",
    "scheduler_pause": "제어 주기 누락",
    "checkpoint_error": "저장 쓰기 오류",
    "zero_data": "모두 0인 표본",
    "imu_freshness": "IMU 읽기 실패와 복구",
    "baro_freshness": "기압계 읽기 실패와 복구",
    "imu_limit": "IMU 범위 초과",
    "pressure_range": "기압 범위 이탈",
}
ISSUES = {
    "firmware_landed": "착륙 상태 미도달",
    "ekf_height": "EKF 고도",
    "ekf_velocity": "EKF 속도",
    "stationary_ekf": "정지 속도 오차",
    "imu_healthy": "IMU 상태",
    "baro_healthy": "기압계 상태",
    "command_history": "명령 이력 불일치",
    "command_source": "명령 사유",
    "end_state": "종료 상태 불일치",
    "no_unarmed_command": "무장·발사 전 명령",
    "request_rejected": "요청 미거부",
    "no_false_launch": "잘못된 발사 인식",
    "stalled_task_detected": "태스크 정지 미감지",
    "valid_low_force": "저가속 오판",
    "sensor_rejected": "입력 이상 미감지",
    "pc_response_budget": "PC 응답 기한",
    "apogee_window": "명령 시점",
    "command_speed": "명령 시 속도",
    "imu_detected": "IMU 이상 미감지",
    "baro_detected": "기압계 이상 미감지",
    "imu_healthy_before": "주입 전 IMU 이상",
    "accepted_before_reset": "재부팅 전 명령 누락",
    "no_reissue_after_reset": "재부팅 후 재수락",
    "imu_held_invalid": "IMU 고정 중 정상 오판",
    "baro_held_invalid": "기압계 고정 중 정상 오판",
}


def failed(case):
    return [k for k, v in case["checks"].items() if not v]


def p0_evidence(rows):
    """Keep targeted checks separate from the all-requirements verdict."""
    indexed = {r["name"]: r for r in rows}
    reset = {}
    for name in ("reset_after_command", "record_active_corrupt", "reset_lost_write"):
        item = indexed.get(name, {})
        # A guarded firmware repeats the release if the record was lost.
        repeats = "reissued_when_unconfirmed" in item.get("checks", {})
        reset[name] = item.get("commands_per_boot") == [1, int(repeats)] and item.get(
            "passed", False
        )
    frozen = {}
    for label in ("imu", "baro"):
        checks = indexed.get(label + "_frozen", {}).get("checks", {})
        frozen[label] = all(
            checks.get(label + "_" + test, False)
            for test in ("healthy_before", "detected", "held_invalid", "recovered")
        )
    times = {}
    for key in ("flight", "monte_carlo", "fault"):
        group = [
            r
            for r in rows
            if r["kind"] == key and r["name"] not in ("unarmed", "combined_gap")
        ]
        offsets = [r["offset_s"] for r in group if r.get("offset_s") is not None]
        single = [
            r
            for r in group
            if r.get("commands") == 1
            and r.get("offset_s") is not None
            and r["checks"].get("single_acceptance", False)
        ]
        times[key] = {
            "total": len(group),
            "before_peak": sum(x < 0 for x in offsets),
            "missing_or_repeated": len(group) - len(single),
            "within_window": sum(
                bool(r["checks"].get("apogee_window")) for r in single
            ),
        }
    return {"resets": reset, "frozen": frozen, "timing": times}


def p0_table(summary, build):
    if "p0" not in summary:
        return ""
    items = ""
    for key, evidence in summary["p0"].items():
        counts = "".join(
            f"<td>{sum(evidence[k].values())} / {len(evidence[k])}</td>"
            for k in ("resets", "frozen")
        )
        trials = evidence["timing"]["monte_carlo"]
        timing = (
            f"{trials['before_peak']} / {trials['total']}"
            if trials["total"]
            else "미실시"
        )
        missing = f"{trials['missing_or_repeated']}건" if trials["total"] else "미실시"
        within = (
            f"{trials['within_window']} / {trials['total']}"
            if trials["total"]
            else "미실시"
        )
        items += (
            f"<tr><th>{build[key]}</th>{counts}<td>{timing}</td>"
            f"<td>{missing}</td><td>{within}</td></tr>"
        )
    emergency = " · ".join(
        f"{build[r['variant']]} {r['offset_s'] * 1000:+.1f} ms"
        if r.get("offset_s") is not None
        else f"{build[r['variant']]} 시차 미측정"
        for r in summary["cases"]
        if r["name"] == "combined_gap"
    )
    return f"""<section><h2>P0 재검증</h2>
    <table><thead><tr><th>제어 코드</th><th>중복 방지 통과</th><th>값 고정 감지·복구 통과</th><th>최고점 전 명령</th><th>누락·중복·판정 불가</th><th>허용 시간 내 1회 수락</th></tr></thead><tbody>{items}</tbody></table>
    <p>마지막 세 열은 몬테카를로 표본에서 집계했습니다. 착륙과 PC 응답 기한은 별도로 판정합니다.</p>
    <p>두 센서의 갱신이 함께 중단된 비상 시험에서 최고점 대비 명령 시차는 다음과 같습니다. {emergency}</p>
    수정 후보는 한 번의 시험 동안 수신기가 명령 수락 기록을 제어기와 독립적으로 유지한다고 가정합니다.
    실물 탑재 장비의 기록 보존이나 기구 작동을 입증하지 않습니다.</section>"""


def stats(rows):
    n = len(rows)
    good = sum(r["passed"] for r in rows)
    result = {
        "total": n,
        "passed": good,
        "failed_checks": dict(Counter(k for r in rows for k in failed(r))),
    }
    for key in ("offset_s", "apogee_m"):
        values = [r[key] for r in rows if r.get(key) is not None]
        if values:
            result[key] = {
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "median": float(np.median(values)),
                "p95": float(np.percentile(values, 95)),
            }
    return result


def label(name):
    if name.startswith("rest_"):
        return "정지 " + name[5:].replace("n", "−").upper()
    if name.startswith("boot_missing_"):
        return "초기화 실패 " + name[13:]
    return NAMES.get(name, name)


def links(row):
    base = escape(f"{row['variant']}/{row['name']}", quote=True)
    name = "report.html" if "timing" in row else "assessment.json"
    return f'<a href="{base}/{name}">상세</a> <a href="{base}/control.csv">CSV</a>'


def cell(row):
    replay = row["kind"] == "replay"
    ok = row["passed"]
    status = "통과" if ok else "미통과"
    issues = " · ".join(ISSUES.get(k, k) for k in failed(row))
    if replay:
        status = "재구성" if row["sensor_reconstruction"] else "일치" if ok else "변경"
        issues = f"{row['different_ticks']} / {row['ticks']}주기 차이" if not ok else ""
    values = []
    if "commands" in row:
        values.append(f"명령 {row['commands']}회")
    if row.get("acceptance"):
        values.append(f"시각 {row['acceptance']['time_s']:.3f} s")
    if len(row.get("commands_per_boot", [])) > 1:
        values.append("부팅별 " + " → ".join(str(n) for n in row["commands_per_boot"]))
    for name, obs in row.get("fault_observations", {}).items():
        if obs["healthy_at_onset"] and obs["detected_s"] is not None:
            values.append(f"{name.upper()} 감지 {obs['detected_s']:.3f} s")
            if obs["healthy_again_s"] is not None:
                values.append(f"복구 {obs['healthy_again_s']:.3f} s")
    if row.get("offset_s") is not None:
        values.append(f"{row['offset_s'] * 1000:+.1f} ms")
    if "ekf_velocity_m_s" in row and row["name"].startswith("rest_"):
        values.append(f"{row['ekf_velocity_m_s']:.3f} m/s")
    if "timing" in row and row["timing"]["deadline_misses"] is not None:
        values.append(f"기한 초과 {row['timing']['deadline_misses']}회")
    css = "muted" if replay else "ok" if ok else "bad"
    return f'<td><b class="{css}">{status}</b> {links(row)}<small>{escape(" · ".join(values))}</small>{escape(issues)}</td>'


def render(summary):
    variants = list(summary["manifests"])
    build = {"original": "원본", "candidate": "수정 후보"}
    records = {(r["name"], r["variant"]): r for r in summary["cases"]}
    criteria = summary["criteria"]
    baseline = records["nominal", "original"]
    sections = []
    navigation = []
    for kind, title in GROUPS.items():
        names = [
            name
            for name, key in records
            if key == "original" and records[name, key]["kind"] == kind
        ]
        if not names:
            continue
        navigation.append(f'<a href="#{kind}">{title}</a>')
        header = "".join(
            f"<th>{build[key]} · {len(names)}건</th>"
            if kind == "replay"
            else f"<th>{build[key]} · {summary['groups'][key][kind]['passed']}/{len(names)} 통과</th>"
            for key in variants
        )
        rows = ""
        for name in names:
            caption = escape(label(name))
            if kind == "replay":
                caption += (
                    f"<small>{escape(records[name, 'original']['input'])}</small>"
                )
            cols = "".join(cell(records[name, key]) for key in variants)
            rows += f"<tr><th>{caption}</th>{cols}</tr>"
        notes = ""
        if kind == "monte_carlo":
            for key in variants:
                data = summary["groups"][key][kind].get("offset_s")
                if data:
                    outside = summary["groups"][key][kind]["failed_checks"].get(
                        "apogee_window", 0
                    )
                    notes += f"<p>{build[key]} 명령 시차 중앙값 {data['median'] * 1000:+.1f} ms · 95백분위 {data['p95'] * 1000:+.1f} ms · 관측 {data['count']}건 · 시점 기준 미충족 {outside}건</p>"
        if kind == "fault":
            notes = "<p>갱신 중단과 값 고정은 1.5초부터 0.5초간 적용했습니다. 주입 전에 이미 비정상이던 입력은 감지 성공으로 처리하지 않았습니다. 두 센서의 동시 갱신 중단에는 별도 비상 판정을 적용했습니다.</p>"
        if kind == "probe":
            notes = "<p>재부팅은 제어 프로세스를 새로 실행해 모의 저장 기록만 넘겼습니다. 명령 수는 재부팅 전후를 합산했습니다.</p>"
        if kind == "replay":
            notes = "<p>원본 기록과의 차이는 동작 변경을 뜻합니다. 후보의 변경 횟수는 합격률에 포함하지 않습니다. 실측 SD 입력은 핀 이력이 없어 진단용으로만 재구성합니다.</p>"
        sections.append(
            f'<section id="{kind}"><h2>{title}</h2>{notes}<table><thead><tr><th>시험</th>{header}</tr></thead><tbody>{rows}</tbody></table></section>'
        )
    cards = ""
    for key in variants:
        row = records["nominal", key]
        d = row["diagnostics"]
        text = " · ".join(
            f"{v['height_rmse_m']:.2f} m" for v in row.get("phase_errors", {}).values()
        )
        cards += f"""<article><small>기본 비행 · {build[key]}</small><strong>{d["imu_unhealthy_ticks"]}주기</strong>
        IMU 정상 비트 해제<p>EKF 고도 RMSE {d["ekf_height_rmse_m"]:.2f} m<br>명령 전후 각각 {text}<br>최종 상태 {escape(row["end_state"])}</p></article>"""
    radio = ""
    if "radio" in baseline:
        navigation.append('<a href="#radio">통신 모의시험</a>')
        trs = ""
        for name, entry in baseline["radio"].items():
            cols = "".join(
                f"<td>{s.get('simulated_rx', 0)} / {s.get('lost', 0)} / {s.get('busy', 0)}</td>"
                for s in entry["results"].values()
            )
            trs += f"<tr><th>{escape(name)}</th>{cols}</tr>"
        radio = f"""<section id="radio"><h2>단방향 통신 모의시험</h2><p>원본의 기본 비행을 재생했습니다. 각 칸은 수신 / 손실 / 송신 중 건너뜀 순서입니다.</p>
        <table><tr><th>프로필</th><th>기본</th><th>손실 확률 10%</th><th>지연 증가</th></tr>{trs}</table></section>"""
    separation = {
        True: "동시 활성화 없음",
        False: "물리 출력과 시험 입력이 함께 켜져 있음",
        None: "설정 확인 필요",
    }[summary["source_separation"]]
    patch = (
        '<a href="candidate.diff">후보 변경점</a>' if "candidate" in variants else ""
    )
    verdict = "기준 충족" if summary["passed"] else "미충족 항목 있음"
    configuration = " · ".join(
        f"{build[k]} {'통과' if all(m['config_isolation'].values()) else '미통과'}"
        for k, m in summary["manifests"].items()
        if "config_isolation" in m
    )
    hardware = ""
    if drivers := summary["manifests"]["original"].get("virtual_drivers"):
        packages = " · ".join(
            f"{escape(entry['name'])} {escape(entry['version'])}"
            for entry in drivers["libraries"]
        )
        hardware = f"""<section><h2>가상 I²C · 실제 센서 드라이버</h2>
        <p>{packages}</p>
        <p>가속도·각속도와 기압을 정수 레지스터에 기록했습니다. 드라이버가 센서값을 읽어 제어기에 전달합니다.
        이전의 직접 입력 로그와 비교하면 양자화로 수치가 달라질 수 있습니다.</p>
        <small>가상 장치 소스 SHA-256 · {escape(drivers["hal_sha256"])}</small></section>"""
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>UARC · 비행 소프트웨어 검증</title><style>
*{{box-sizing:border-box}}body{{background:#f2f5f7;color:#132e40;max-width:1080px;margin:auto;padding:28px 14px;font:15px/1.55 system-ui,sans-serif}}
header,article,section{{background:white;border:1px solid #d8e3e8;border-radius:14px;padding:20px;margin-bottom:18px}}
header{{background:#123047;color:#fff}}header a,header small{{color:#9fe8e2}}h1,h2,p{{margin:0 0 12px}}h1{{font-size:26px}}h2{{font-size:19px}}
nav{{display:flex;flex-wrap:wrap;gap:10px 18px;margin:0 0 18px}}section:target{{border-color:#157f7b}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(255px,1fr));gap:16px}}section{{overflow-x:auto}}strong{{font-size:28px;display:block}}
table{{border-collapse:collapse;width:100%;min-width:555px;table-layout:fixed}}th,td{{padding:11px 8px;text-align:left;vertical-align:top;border-top:1px solid #dde6ec;overflow-wrap:anywhere}}
th:first-child{{width:26%}}thead{{background:#edf4f7}}small,.muted{{display:block;color:#4b6273}}a{{color:#066782;margin-left:9px}}.ok{{color:#007365}}.bad{{color:#ab311f}}b.muted{{display:inline}}
</style><header><small>UARC  /  AVIONICS  /  PC 200 Hz</small><h1>비행 소프트웨어 검증 · {verdict}</h1>
<p>원본 설정 점검 결과는 ‘{separation}’입니다. 시험은 실물 출력·USB·무선 송신을 차단했습니다. 모든 수치는 PC 모의시험 결과입니다.</p>
<a href="summary.json">전체 JSON</a><a href="comparison.csv">시험별 비교표</a>{patch}</header>
<nav>{"".join(navigation)}</nav><main>{cards}</main>
{hardware}
{p0_table(summary, build)}
<section><h2>이번 실행에 적용한 임시 기준</h2>
<p>물리 출력과 시험 입력의 동시 활성화를 막는지 설정 두 가지를 컴파일해 확인했습니다. {configuration}</p>
<p>최고점 대비 명령 시차 {criteria["earliest_offset_s"]:+.3f} ~ {criteria["latest_offset_s"]:+.3f} s · 최저 고도 {criteria["min_command_height_m"]} m · 수직속도 절댓값 {criteria["max_abs_command_speed_m_s"]} m/s 이하</p>
<p>EKF 고도·속도 RMSE 한도 {criteria["max_ekf_height_rmse_m"]} m, {criteria["max_ekf_velocity_rmse_m_s"]} m/s · 펌웨어 착륙 상태 {"필수" if criteria["require_firmware_landing"] else "별도 관찰"}.</p>
시뮬레이터 착륙과 펌웨어 종료 상태를 따로 검사했습니다. 통과 여부는 해당 시험의 관찰 조건에만 적용됩니다. 실물 기구 동작과 탑재 보드의 실행 시간은 미검증입니다.</section>
{"".join(sections)}{radio}</html>"""


def finish(out, summary):
    cases = summary["cases"]
    summary["p0"] = {
        v: p0_evidence([r for r in cases if r["variant"] == v])
        for v in summary["manifests"]
    }
    summary["groups"] = {
        v: {
            k: stats([r for r in cases if r["variant"] == v and r["kind"] == k])
            for k in GROUPS
        }
        for v in summary["manifests"]
    }
    summary["passed"] = summary["source_separation"] is True and all(
        r["passed"]
        for r in cases
        if r["kind"] != "replay" or r["variant"] == "original"
    )
    with (out / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "variant",
                "case",
                "kind",
                "passed",
                "failed_checks",
                "commands",
                "offset_s",
                "end_state",
                "imu_unhealthy_ticks",
                "ekf_height_rmse_m",
                "deadline_misses",
                "changed_ticks",
            ]
        )
        for case in cases:
            d = case.get("diagnostics", {})
            writer.writerow(
                [
                    case["variant"],
                    case["name"],
                    case["kind"],
                    case["passed"],
                    " ".join(failed(case)),
                    case.get("commands"),
                    case.get("offset_s"),
                    case.get("end_state"),
                    d.get("imu_unhealthy_ticks"),
                    d.get("ekf_height_rmse_m"),
                    case.get("timing", {}).get("deadline_misses"),
                    case.get("different_ticks"),
                ]
            )
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    (out / "index.html").write_text(render(summary), encoding="utf-8")
    return summary["passed"]
