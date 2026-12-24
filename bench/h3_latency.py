"""H3(RQ3) 지연 측정과 S3 동시 부하에 쓰는 요청 발생기.

무엇을 재나
    한 주소에 요청을 N번 보내고, 요청마다 상태 코드와 지연(보낸 때 ~ 본문을 다 받은 때)을 원자료 CSV에 한 줄씩 남긴다.
    --concurrency 1 이면 한 번에 하나씩(지연 측정), 2 이상이면 그만큼 동시에(S3 부하).

입력
    --base-url   gateway 주소 (측정 PC 안: http://localhost:8080). 측정 스크립트는 측정 PC 안에서 돌린다 (측정 조건 2절)
    --path       부를 경로. {user} 자리에 측정용 유저가 들어간다. 예: "/api/v1/comment/{user}?scope=light"
    --users      쓸 가명 (쉼표). 생략하면 대응표의 전부. 요청마다 돌아가며 쓴다
    MEASURE_USERS_FILE  가명 → 실제 이름 JSON 파일 경로 (환경 변수, common.py)

출력
    --out 의 CSV에 덧붙인다. 열은 측정 조건 8절과 같다.

예
    # 지연: 워밍업 150회는 버리고 100회 기록 (세트 1, MSA)
    python bench/h3_latency.py --version msa --rq rq3 --scenario latency --domain tetris --set 1 \
        --path "/api/v1/comment/{user}?scope=light" --warmup 150 --n 100 --out results/raw/2026-12-22_pc24_msa_rq3.csv
    # S3: 동시 100으로 400건
    python bench/h3_latency.py --version msa --rq rq2 --scenario s3-c100 --domain tetris --set 1 \
        --path "/api/v1/comment/{user}?scope=light" --n 400 --concurrency 100 --out ...

주의
    finesse-api 는 같은 유저의 동시 light 요청을 하나로 합칠 수 있다 (docs/measure-conditions-diff.md 확인 필요 1).
    S3에서는 --users 를 여러 명 주어 요청마다 다른 유저가 가게 하거나, 합쳐지지 않음을 먼저 확인한다.
"""

from __future__ import annotations

import argparse
import itertools
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CsvSink, Target, call, check_version, load_users, now_iso  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--version", required=True, type=check_version, help="msa | mono")
    p.add_argument("--rq", required=True, help="rq1 | rq2 | rq3")
    p.add_argument("--scenario", required=True, help="예: latency, s3-c100")
    p.add_argument("--domain", required=True, help="tetris | chess")
    p.add_argument("--set", required=True, type=int, help="세트 번호 (MSA·독립 앱 교대 세트)")
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--path", required=True)
    p.add_argument("--users", default="", help="쓸 가명 (쉼표). 생략하면 대응표 전부")
    p.add_argument("--n", type=int, default=100, help="기록할 요청 수")
    p.add_argument("--warmup", type=int, default=0, help="기록하지 않고 먼저 보낼 요청 수")
    p.add_argument("--concurrency", type=int, default=1)
    p.add_argument("--timeout", type=float, default=130.0, help="요청 하나의 제한 초 (heavy SSE 120초 + 여유)")
    p.add_argument("--note", default="", help="모든 줄의 note 열에 붙일 말 (예: test-gen 5000ms)")
    p.add_argument("--out", required=True)
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    users = load_users()
    aliases = [u.strip() for u in a.users.split(",") if u.strip()] or sorted(users)
    unknown = [u for u in aliases if u not in users]
    if unknown:
        raise SystemExit(f"대응표에 없는 가명: {unknown}")
    target = Target(a.base_url, a.path)
    run_id = uuid.uuid4().hex[:8]
    cycle = itertools.cycle(aliases)
    cycle_lock = threading.Lock()

    def next_alias() -> str:
        with cycle_lock:
            return next(cycle)

    # 워밍업: 기록하지 않는다
    for _ in range(a.warmup):
        alias = next_alias()
        call(target.url_for(users[alias]), a.timeout)

    sink = CsvSink(a.out)
    counts: dict[int, int] = {}
    counts_lock = threading.Lock()

    def one(_: int) -> None:
        alias = next_alias()
        ts = now_iso()
        r = call(target.url_for(users[alias]), a.timeout)
        note = "; ".join(x for x in (a.note, r.note) if x)
        sink.write(version=a.version, rq=a.rq, scenario=a.scenario, domain=a.domain, set=a.set,
                   run_id=run_id, timestamp=ts, endpoint=target.label_for(alias), status=r.status,
                   latency_ms=f"{r.latency_ms:.1f}", note=note)
        with counts_lock:
            counts[r.status] = counts.get(r.status, 0) + 1

    try:
        if a.concurrency <= 1:
            for i in range(a.n):
                one(i)
        else:
            with ThreadPoolExecutor(max_workers=a.concurrency) as pool:
                list(pool.map(one, range(a.n)))
    finally:
        sink.close()

    summary = ", ".join(f"{k}:{v}" for k, v in sorted(counts.items()))
    print(f"run_id={run_id} n={a.n} 상태별={summary} → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
