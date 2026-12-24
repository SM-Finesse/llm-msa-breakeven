"""RQ2 장애 영향 측정: 도메인 API에 일정 부하를 걸어 둔 채 장애를 넣고, 구간별 응답과 복구 시간을 남긴다.

시나리오 (측정 조건 고정 문서 4절)
    S1 llm-server(시험 서버) 중지   --fault-cmd "docker compose stop test-gen"      --recover-cmd "docker compose start test-gen"
    S2 엔진 중지 (MSA만)             --fault-cmd "docker compose stop comment-engine" --recover-cmd "docker compose start comment-engine"
    S4 시험 서버 오류                 test-gen 을 FAIL_RATE=100 으로 다시 띄우는 명령 (S4 정의 확정 전, handover-infra.md 2절)
    S5 앱 하나 중지 (독립 앱만)        그 앱의 stop / start
    S6 코멘트 모듈 메모리 고갈         --fault-cmd 에 주입 호출, --watch-container 로 프로세스 종료(t_down)를 기다린다

구간 (CSV note 열의 phase=)
    normal      기준값 (--baseline 초)
    fault       장애를 넣은 뒤 (S6: t0 ~ t_down, 그 밖: --fault-seconds 초)
    down        S6에서 프로세스가 죽은 뒤 (--after-down 초)
    recovering  복구 명령 뒤, 코멘트가 처음 2xx 를 줄 때까지
    recovered   그 뒤 --tail 초

입력
    --domain-path  부하를 걸 도메인 API (분야=경로, 여러 번). 코멘트 엔드포인트는 넣지 않는다 (「성공」에서 뺌)
    --comment-path 코멘트 응답을 따로 셀 경로 (분야=경로, 여러 번). 복구 시간은 이 경로의 첫 2xx 로 잰다
    MEASURE_USERS_FILE  가명 대응표 (common.py)

출력
    --out CSV (8절 열) + 같은 이름 .events.json (t0, t_down, 복구 명령 시각, 첫 정상 응답 시각, 복구 시간)

한계 (정할 것)
    복구 판정은 지금 「코멘트 경로의 첫 2xx」다. 그런데 칩은 엔진이 실패해도 대체 문장으로 200을 줄 수 있어서
    (S1·S4), 상태 코드만으로는 정상 문장과 대체 문장을 가르지 못한다. 대체 문장 여부를 응답 본문으로 가르는 기준이
    정해지면 call() 이 본문을 돌려주게 고쳐 판정에 넣는다.

명령은 셸로 돌린다 (측정 PC의 PowerShell·Git Bash 그대로). commentengine 폴더에서 실행하거나 --workdir 을 준다.

예 (S2, MSA)
    python bench/h2_fault.py --version msa --scenario s2 --set 1 --workdir ../commentengine \
        --domain-path tetris=/api/v1/stats/{user} --comment-path tetris="/api/v1/comment/{user}?scope=light" \
        --fault-cmd "docker compose stop comment-engine" --recover-cmd "docker compose start comment-engine" \
        --out results/raw/2026-12-22_pc24_msa_s2.csv
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CsvSink, Target, call, check_version, load_users, now_iso  # noqa: E402


class Phase:
    """지금 구간 이름. 부하 스레드가 줄마다 읽는다."""

    def __init__(self):
        self._v = "normal"
        self._lock = threading.Lock()
        self.marks: list[tuple[str, str]] = [(now_iso(), "normal")]

    def set(self, v: str) -> None:
        with self._lock:
            self._v = v
            self.marks.append((now_iso(), v))

    def get(self) -> str:
        with self._lock:
            return self._v


def parse_pairs(items: list[str]) -> list[tuple[str, str]]:
    out = []
    for it in items:
        if "=" not in it:
            raise SystemExit(f"분야=경로 모양이어야 합니다: {it}")
        d, p = it.split("=", 1)
        out.append((d.strip(), p.strip()))
    return out


def run_cmd(cmd: str, workdir: str | None) -> tuple[str, int]:
    ts = now_iso()
    proc = subprocess.run(cmd, shell=True, cwd=workdir, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"⚠ 명령 실패 ({proc.returncode}): {cmd}\n{proc.stderr.strip()}", file=sys.stderr)
    return ts, proc.returncode


def watch_die(container: str, workdir: str | None, result: dict, ready: threading.Event) -> subprocess.Popen:
    """docker events 로 컨테이너 종료를 기다린다. 받으면 result['t_down'] 에 시각을 넣는다."""
    proc = subprocess.Popen(
        ["docker", "events", "--filter", f"container={container}", "--filter", "event=die",
         "--format", "{{.TimeNano}}"],
        cwd=workdir, stdout=subprocess.PIPE, text=True)

    def reader():
        ready.set()
        line = proc.stdout.readline().strip()
        if line:
            result["t_down_local"] = now_iso()
            result["t_down_docker_ns"] = int(line)
    threading.Thread(target=reader, daemon=True).start()
    return proc


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--version", required=True, type=check_version)
    p.add_argument("--scenario", required=True, help="s1 s2 s4 s5 s6")
    p.add_argument("--set", required=True, type=int)
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--domain-path", action="append", required=True)
    p.add_argument("--comment-path", action="append", default=[])
    p.add_argument("--users", default="")
    p.add_argument("--rate", type=float, default=2.0, help="분야마다 초당 도메인 API 요청 수")
    p.add_argument("--comment-rate", type=float, default=0.5, help="분야마다 초당 코멘트 요청 수")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--baseline", type=float, default=60.0)
    p.add_argument("--fault-cmd", required=True)
    p.add_argument("--fault-seconds", type=float, default=60.0, help="S6 아닐 때 장애를 유지하는 시간")
    p.add_argument("--watch-container", help="S6: 이 컨테이너의 die 이벤트를 t_down 으로 잡는다")
    p.add_argument("--max-fault-seconds", type=float, default=300.0, help="S6: t_down 을 기다리는 최대 시간")
    p.add_argument("--after-down", type=float, default=60.0)
    p.add_argument("--recover-cmd", required=True)
    p.add_argument("--max-recovery", type=float, default=300.0)
    p.add_argument("--tail", type=float, default=30.0)
    p.add_argument("--workdir", default=None, help="명령을 돌릴 폴더 (commentengine 체크아웃)")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)

    users = load_users()
    aliases = [u.strip() for u in a.users.split(",") if u.strip()] or sorted(users)
    domains = parse_pairs(a.domain_path)
    comments = parse_pairs(a.comment_path)
    run_id = uuid.uuid4().hex[:8]
    sink = CsvSink(a.out)
    phase = Phase()
    stop = threading.Event()
    first_ok_after_recover: dict[str, str] = {}
    recover_started = threading.Event()

    def loop(domain: str, path: str, rate: float, kind: str):
        target = Target(a.base_url, path)
        cyc = itertools.cycle(aliases)
        period = 1.0 / rate
        while not stop.is_set():
            t_start = time.perf_counter()
            alias = next(cyc)
            ts = now_iso()
            ph = phase.get()
            r = call(target.url_for(users[alias]), a.timeout)
            note = f"phase={ph}; kind={kind}" + (f"; {r.note}" if r.note else "")
            sink.write(version=a.version, rq="rq2", scenario=a.scenario, domain=domain, set=a.set,
                       run_id=run_id, timestamp=ts, endpoint=target.label_for(alias), status=r.status,
                       latency_ms=f"{r.latency_ms:.1f}", note=note)
            if kind == "comment" and recover_started.is_set() and 200 <= r.status < 300 \
                    and domain not in first_ok_after_recover:
                first_ok_after_recover[domain] = now_iso()
            time.sleep(max(0.0, period - (time.perf_counter() - t_start)))

    threads = [threading.Thread(target=loop, args=(d, pth, a.rate, "domain"), daemon=True) for d, pth in domains]
    threads += [threading.Thread(target=loop, args=(d, pth, a.comment_rate, "comment"), daemon=True)
                for d, pth in comments]
    for t in threads:
        t.start()

    events: dict = {"run_id": run_id, "version": a.version, "scenario": a.scenario, "set": a.set}
    watcher = None
    try:
        print(f"[{run_id}] 기준값 {a.baseline:.0f}초")
        time.sleep(a.baseline)

        if a.watch_container:
            ready = threading.Event()
            watcher = watch_die(a.watch_container, a.workdir, events, ready)
            ready.wait(5)
            time.sleep(1)   # docker events 가 구독을 마칠 시간

        phase.set("fault")
        events["t0"], events["fault_cmd_rc"] = run_cmd(a.fault_cmd, a.workdir)
        print(f"[{run_id}] 장애 넣음 t0={events['t0']}")

        if a.watch_container:
            deadline = time.monotonic() + a.max_fault_seconds
            while "t_down_local" not in events and time.monotonic() < deadline:
                time.sleep(0.2)
            if "t_down_local" not in events:
                print(f"⚠ {a.max_fault_seconds:.0f}초 안에 {a.watch_container} 가 죽지 않음 (새는 속도를 올릴 것)")
                events["t_down_local"] = None
            else:
                phase.set("down")
                print(f"[{run_id}] 프로세스 종료 t_down={events['t_down_local']}")
                time.sleep(a.after_down)
        else:
            time.sleep(a.fault_seconds)

        phase.set("recovering")
        recover_started.set()
        events["recover_cmd_at"], events["recover_cmd_rc"] = run_cmd(a.recover_cmd, a.workdir)
        print(f"[{run_id}] 복구 명령 {events['recover_cmd_at']}")

        if comments:
            deadline = time.monotonic() + a.max_recovery
            while len(first_ok_after_recover) < len(comments) and time.monotonic() < deadline:
                time.sleep(0.2)
        phase.set("recovered")
        time.sleep(a.tail)
    finally:
        stop.set()
        for t in threads:
            t.join(timeout=a.timeout + 5)
        if watcher:
            watcher.terminate()
        sink.close()

    events["first_ok_after_recover"] = first_ok_after_recover
    events["phase_marks"] = phase.marks
    from datetime import datetime
    def secs(a_iso, b_iso):
        return (datetime.fromisoformat(b_iso) - datetime.fromisoformat(a_iso)).total_seconds()
    events["recovery_seconds"] = {d: round(secs(events["recover_cmd_at"], t), 3)
                                  for d, t in first_ok_after_recover.items()}
    if events.get("t_down_local"):
        events["t0_to_down_seconds"] = round(secs(events["t0"], events["t_down_local"]), 3)
    Path(a.out).with_suffix(".events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2),
                                                       encoding="utf-8")
    print(f"[{run_id}] 끝. 복구 시간 {events['recovery_seconds']} → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
