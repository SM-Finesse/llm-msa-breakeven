"""워밍업 횟수를 규칙으로 정한다 (측정 조건 고정 문서 6절).

규칙
    500회를 보낸다 → 20회 이동 중앙값이 마지막 100회 중앙값의 ±5% 안에 들어가 **끝까지 머무는** 첫 지점을 찾는다
    → 50 단위로 올림, 최소 100. 이 값이 그 분야·구조의 워밍업 횟수다.
    (이동 중앙값의 위치는 창의 마지막 요청 번호로 센다. 예: 1~20번 창 = 20번)

입력
    --from-csv  이미 잰 원자료 CSV에서 지연을 읽는다 (version·domain·scenario 로 거른다)
    또는 h3_latency.py 와 같은 인자로 직접 500회를 보낸다 (--live)

출력
    화면에 결정값과 근거(안정 시작 지점, 마지막 100회 중앙값)를 찍는다. --out 을 주면 원자료도 CSV로 남긴다.

예
    python bench/warmup_probe.py --live --version msa --domain tetris --path "/api/v1/comment/{user}?scope=light" \
        --out results/raw/2026-12-22_pc24_msa_warmup.csv
    python bench/warmup_probe.py --from-csv results/raw/2026-12-22_pc24_msa_warmup.csv --version msa --domain tetris
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

WINDOW = 20
TAIL = 100
TOLERANCE = 0.05
ROUND_TO = 50
MINIMUM = 100
PROBE_N = 500


def decide_warmup(latencies: list[float], window: int = WINDOW, tail: int = TAIL,
                  tolerance: float = TOLERANCE, round_to: int = ROUND_TO, minimum: int = MINIMUM) -> dict:
    """규칙대로 워밍업 횟수를 정한다. 근거 값도 같이 돌려준다.

    stable_from: 이 번호(1부터 셈)의 이동 중앙값부터 끝까지 전부 ±tolerance 안. 끝까지 못 들어가면 None
    """
    if len(latencies) < tail + window:
        raise ValueError(f"요청이 너무 적습니다: {len(latencies)}회 (최소 {tail + window}회)")
    ref = statistics.median(latencies[-tail:])
    lo, hi = ref * (1 - tolerance), ref * (1 + tolerance)
    rolling = [statistics.median(latencies[i - window:i]) for i in range(window, len(latencies) + 1)]
    # rolling[k] 는 (k+window)번째 요청에서 끝나는 창
    stable_from = None
    for k in range(len(rolling) - 1, -1, -1):
        if lo <= rolling[k] <= hi:
            stable_from = k + window
        else:
            break
    if stable_from is None:
        decided = None
    else:
        decided = max(minimum, math.ceil(stable_from / round_to) * round_to)
    return {"warmup": decided, "stable_from": stable_from, "tail_median_ms": ref,
            "band_ms": (lo, hi), "n": len(latencies)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-csv", nargs="+")
    src.add_argument("--live", action="store_true")
    p.add_argument("--version", required=True)
    p.add_argument("--domain", required=True)
    p.add_argument("--scenario", default="warmup")
    p.add_argument("--path", help="--live 일 때 부를 경로 ({user})")
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--users", default="", help="쓸 가명 (쉼표). 생략하면 --domain 가명 전부 (h3_latency 와 같음)")
    p.add_argument("--n", type=int, default=PROBE_N)
    p.add_argument("--out", help="--live 원자료를 남길 CSV")
    a = p.parse_args(argv)

    if a.live:
        if not a.path or not a.out:
            raise SystemExit("--live 에는 --path 와 --out 이 필요합니다.")
        import h3_latency
        h3_latency.main(["--version", a.version, "--rq", "rq3", "--scenario", a.scenario, "--domain", a.domain,
                         "--set", "0", "--base-url", a.base_url, "--path", a.path, "--users", a.users,
                         "--n", str(a.n), "--out", a.out])
        files = [a.out]
    else:
        files = a.from_csv

    from common import read_rows
    rows = [r for r in read_rows(files)
            if r["version"] == a.version and r["domain"] == a.domain and r["scenario"] == a.scenario]
    ok = [float(r["latency_ms"]) for r in rows if r["status"].startswith("2")]
    bad = len(rows) - len(ok)
    res = decide_warmup(ok)
    lo, hi = res["band_ms"]
    print(f"{a.version}/{a.domain}: 2xx {len(ok)}회 (그 밖 {bad}회 제외)")
    print(f"  마지막 {TAIL}회 중앙값 {res['tail_median_ms']:.1f}ms, 허용 범위 {lo:.1f}~{hi:.1f}ms")
    if res["warmup"] is None:
        print("  ⚠ 마지막 창까지 범위 안에 머물지 못함 → 500회로 부족. 더 보내거나 PC 상태를 확인할 것")
        return 1
    print(f"  안정 시작 {res['stable_from']}번째 → 워밍업 결정값 {res['warmup']}회 (측정 조건 문서 6절 「결정값」에 적는다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
