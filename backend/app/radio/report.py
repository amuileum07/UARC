"""Radio evidence stays separate from the 5 ms controller verdict."""

import csv
import json
from collections import Counter
from html import escape
from pathlib import Path

from app.schemas.radio import LoRaSPI

from .codec import NAMES, PACKET_SIZE, Telemetry
from .session import Session, airtime_ms

MODES = {"simulate": "모의 전송", "send": "직렬 송신", "receive": "지상국 수신"}
LABELS = {
    "simulated_rx": "모의 수신",
    "busy": "이전 전송 진행 중",
    "lost": "설정에 따른 모의 손실",
    "written": "직렬 쓰기 완료",
    "radio_ok": "모듈 성공 응답",
    "received": "유효한 수신 패킷",
    "offline": "연결 중단 후 생략",
    "failed": "전송 실패",
}


def save(run: Session, output: Path) -> dict:
    counts = Counter(row["status"] for row in run.rows)
    times = [row["duration_ms"] for row in run.rows if row["duration_ms"] is not None]
    report = {
        "mode": run.mode,
        "settings": run.config.model_dump(mode="json"),
        "packet_bytes": PACKET_SIZE,
        "records": len(run.rows),
        "counts": dict(counts),
        "invalid_frames": run.invalid,
        "sequence_gaps": run.gaps,
        "repeated_or_old": run.repeated_or_old,
        "error": run.error,
        "uart_tx_bytes": sum(row["uart_tx_bytes"] for row in run.rows),
        "max_duration_ms": max(times, default=None),
        "estimated_airtime_ms": airtime_ms(run.config)
        if isinstance(run.config, LoRaSPI)
        else None,
        "ground_reception_observed": bool(counts["received"]),
    }
    columns = [
        *Telemetry.__annotations__,
        "status",
        "uart_tx_bytes",
        "duration_ms",
        "source",
        "rssi_dbm",
        "snr_db",
    ]
    if run.mode == "receive":
        columns.append("rx_elapsed_ms")
    with (output / "radio.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(run.rows)
    (output / "radio.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    lines = "".join(
        f"<tr><th>{escape(LABELS.get(k, k))}</th><td>{n:,}</td></tr>"
        for k, n in counts.items()
    )
    notes = {
        "simulate": "모의 직렬 전송과 설정한 링크 지연을 합산했습니다. 실제 무선 송수신과 신호 세기는 측정하지 않았습니다.",
        "send": "직렬 쓰기와 모듈 회신은 지상국 애플리케이션의 수신을 보장하지 않습니다.",
        "receive": "첫 수신 이후의 순번 간격을 송신원별로 집계합니다. 송신 측에서 건너뛴 패킷도 포함됩니다.",
    }
    duration = f"최장 처리 시간 {max(times):.2f} ms" if times else ""
    if report["estimated_airtime_ms"] is not None:
        duration += f" · LoRa 패킷의 예상 전파 점유 시간 {report['estimated_airtime_ms']:.3f} ms"
    html = f"""<!doctype html><html lang="ko"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>UARC · 무선 텔레메트리</title>
    <style>body{{max-width:780px;margin:6vh auto;padding:0 18px;font:16px/1.6 system-ui,sans-serif;color:#173342}}
    table{{width:100%;border-collapse:collapse}}th,td{{padding:10px 12px;border-bottom:1px solid #dae3ea}}
    th{{text-align:left;background:#f3f7fa}}td{{text-align:right}}a,small{{color:#096b76}}strong{{color:#ad3529}}</style>
    <small>UARC · {MODES[run.mode]} · {run.config.period_ms} ms · {PACKET_SIZE} B</small>
    <h1>{NAMES[run.config.kind]}</h1><p>{notes[run.mode]}</p><strong>{escape(run.error or "")}</strong>
    <table>{lines}<tr><th>형식 또는 검증 오류</th><td>{run.invalid}</td></tr>
    <tr><th>수신 순번 누락 / 중복·역순</th><td>{run.gaps} / {run.repeated_or_old}</td></tr></table>
    <p>{duration.lstrip(" ·")}</p><a href="radio.csv">패킷별 CSV</a> · <a href="radio.json">설정 및 결과 JSON</a></html>"""
    (output / "radio.html").write_text(html, encoding="utf-8")
    return report
