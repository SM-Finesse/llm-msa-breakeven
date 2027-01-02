"""bench 스크립트가 같이 쓰는 것: 원자료 CSV 형식, 측정용 유저 가명, HTTP 한 번 부르기.

원자료 CSV 열은 측정 조건 고정 문서 8절과 같다:
    version, rq, scenario, domain, set, run_id, timestamp, endpoint, status, latency_ms, note

측정용 유저:
    실제 유저명은 이 레포에 두지 않는다 (공개 레포). 가명 → 실제 이름 대응표는 JSON 파일 하나로 두고
    환경 변수 MEASURE_USERS_FILE 로 경로만 알려 준다. 예: {"T01": "<실제 이름>", "C01": "<실제 이름>"}
    가명은 테트리스 T01~, 체스 C01~ (12/24 위성훈). 예전 이름 BENCH_USERS 도 읽는다.
    CSV와 화면에는 가명만 나온다. 대응표 파일은 위성훈만 보관한다 (측정 조건 2절).

표준 라이브러리만 쓴다 (측정 PC에 pip 설치를 늘리지 않기 위해). Python 3.11 이상.
"""

from __future__ import annotations

import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

CSV_COLUMNS = [
    "version", "rq", "scenario", "domain", "set", "run_id",
    "timestamp", "endpoint", "status", "latency_ms", "note",
]
VERSIONS = ("msa", "mono")


def now_iso() -> str:
    """UTC 시각, 밀리초까지 (측정 PC 시계 기준)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_users(path: str | None = None) -> dict[str, str]:
    """가명 → 실제 유저명. path 가 없으면 MEASURE_USERS_FILE(예전 이름 BENCH_USERS) 환경 변수."""
    path = path or os.environ.get("MEASURE_USERS_FILE") or os.environ.get("BENCH_USERS")
    if not path:
        raise SystemExit("측정용 유저 대응표가 없습니다. MEASURE_USERS_FILE 환경 변수에 JSON 파일 경로를 주세요.")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise SystemExit("대응표는 {\"가명\": \"실제 이름\"} 모양의 JSON 객체여야 합니다.")
    return {str(k): str(v) for k, v in data.items()}


# 가명 앞 글자로 분야를 가른다 (테트리스 T01~, 체스 C01~). 대응표에는 두 분야가 섞여 있다.
DOMAIN_PREFIX = {"tetris": "T", "chess": "C"}


def aliases_for_domain(users: dict[str, str], domain: str, wanted: str = "") -> list[str]:
    """이번 분야에 쓸 가명. wanted(쉼표)가 비면 대응표에서 그 분야 가명 전부, 주면 그 분야 것인지 확인한다."""
    prefix = DOMAIN_PREFIX.get(domain)
    if prefix is None:
        raise SystemExit(f"--domain 은 {' | '.join(DOMAIN_PREFIX)} 중 하나: {domain}")
    picked = [u.strip() for u in wanted.split(",") if u.strip()]
    if not picked:
        picked = sorted(u for u in users if u.upper().startswith(prefix))
        if not picked:
            raise SystemExit(f"대응표에 {domain} 가명({prefix}01~)이 없습니다.")
        return picked
    unknown = [u for u in picked if u not in users]
    if unknown:
        raise SystemExit(f"대응표에 없는 가명: {unknown}")
    other = [u for u in picked if not u.upper().startswith(prefix)]
    if other:
        raise SystemExit(f"{domain} 측정에 다른 분야 가명: {other} ({prefix}01~ 만 씀)")
    return picked


@dataclass(frozen=True)
class Target:
    """부를 주소 하나. path 의 {user} 자리에 실제 이름이 들어가고, CSV에는 가명이 들어간다."""
    base_url: str
    path: str

    def url_for(self, real_name: str) -> str:
        return self.base_url.rstrip("/") + self.path.replace("{user}", urllib.parse.quote(real_name, safe=""))

    def label_for(self, alias: str) -> str:
        return self.path.replace("{user}", alias)


@dataclass
class Result:
    status: int          # HTTP 상태. 연결 실패·시간 초과는 0
    latency_ms: float    # 요청을 보낸 때부터 본문을 다 받은 때까지
    note: str = ""


def call(url: str, timeout_s: float, method: str = "GET") -> Result:
    """한 번 부르고 본문까지 다 읽는다 (SSE는 스트림이 끝날 때까지). 예외를 밖으로 던지지 않는다."""
    req = urllib.request.Request(url, method=method, headers={"Accept": "*/*"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            resp.read()
            return Result(resp.status, (time.perf_counter() - t0) * 1000)
    except urllib.error.HTTPError as e:
        try:
            e.read()
        except Exception:
            pass
        return Result(e.code, (time.perf_counter() - t0) * 1000)
    except Exception as e:  # 연결 거부, 시간 초과 등
        return Result(0, (time.perf_counter() - t0) * 1000, type(e).__name__)


class CsvSink:
    """원자료 CSV에 한 줄씩 덧붙인다. 파일이 없으면 머리줄부터 쓴다. 여러 스레드에서 불러도 된다."""

    def __init__(self, path: str | Path):
        import threading
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        new = not self.path.exists() or self.path.stat().st_size == 0
        self._fh = self.path.open("a", newline="", encoding="utf-8")
        self._w = csv.DictWriter(self._fh, fieldnames=CSV_COLUMNS)
        if new:
            self._w.writeheader()

    def write(self, **row) -> None:
        missing = set(CSV_COLUMNS) - row.keys()
        if missing:
            raise ValueError(f"CSV 열이 빠졌습니다: {sorted(missing)}")
        with self._lock:
            self._w.writerow({k: row[k] for k in CSV_COLUMNS})
            self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def read_rows(paths: list[str]) -> list[dict]:
    rows: list[dict] = []
    for p in paths:
        with open(p, newline="", encoding="utf-8") as fh:
            rows.extend(csv.DictReader(fh))
    return rows


def check_version(v: str) -> str:
    if v not in VERSIONS:
        raise SystemExit(f"--version 은 {VERSIONS} 중 하나여야 합니다: {v}")
    return v
