"""원자료 CSV를 분석한다 (측정 조건 고정 문서 7절).

두 가지를 한다
    compare   MSA와 독립 앱의 지연 비교 — 중앙값 차이, Hodges-Lehmann 추정량, 부트스트랩 95% 신뢰구간,
              세트별 차이와 표준편차, Mann-Whitney U (보조)
    increase  한 구조 안에서 두 시나리오의 p95 차이 — S3 「p95 증가량 = 장애 p95 − 정상 p95」 + 부트스트랩 95% 신뢰구간

공통 규칙 (7절)
    이상치는 지우지 않는다. 지연 통계는 2xx 응답만 쓰고, 그 밖(타임아웃·오류)은 개수를 따로 센다.
    부트스트랩은 10,000회, 난수 시드 20261207. 검정은 보조로만 보고한다. 해석 기준선(100ms·1초 등)으로 결론을 내리지 않는다.

예
    python bench/analyze.py compare results/raw/*_rq3.csv --rq rq3 --scenario latency --domain tetris
    python bench/analyze.py increase results/raw/*_s3*.csv --version msa --domain tetris \
        --baseline-scenario s3-normal --fault-scenario s3-c100

표준 라이브러리만 쓴다. 차이는 늘 「MSA − 독립 앱」(compare), 「장애 − 정상」(increase) 방향이다.
"""

from __future__ import annotations

import argparse
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_rows  # noqa: E402

BOOT_B = 10_000
SEED = 20261207


# ---------- 통계 (단위 시험: bench/tests/test_analyze.py) ----------

def percentile(xs: list[float], q: float) -> float:
    """선형 보간 분위수 (numpy 기본, 'linear'). q 는 0~100."""
    if not xs:
        raise ValueError("빈 목록")
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def hodges_lehmann(x: list[float], y: list[float]) -> float:
    """두 표본 위치 차이의 Hodges-Lehmann 추정량 = 모든 (x_i − y_j) 의 중앙값."""
    return statistics.median([a - b for a in x for b in y])


def bootstrap_ci(x: list[float], y: list[float], stat, b: int = BOOT_B, seed: int = SEED,
                 level: float = 0.95) -> tuple[float, float]:
    """두 표본을 각각 복원 추출해 stat(x*) − stat(y*) 의 백분위 신뢰구간."""
    rng = random.Random(seed)
    diffs = []
    for _ in range(b):
        xs = rng.choices(x, k=len(x))
        ys = rng.choices(y, k=len(y))
        diffs.append(stat(xs) - stat(ys))
    alpha = (1 - level) / 2 * 100
    return percentile(diffs, alpha), percentile(diffs, 100 - alpha)


def mann_whitney(x: list[float], y: list[float]) -> tuple[float, float]:
    """Mann-Whitney U (x 기준)와 양측 p값. 정규 근사, 동점 보정, 연속성 보정."""
    n1, n2 = len(x), len(y)
    allv = sorted([(v, 0) for v in x] + [(v, 1) for v in y])
    ranks = [0.0] * len(allv)
    tie_term = 0.0
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[k] = r
        t = j - i + 1
        tie_term += t ** 3 - t
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(ranks, allv) if g == 0)
    u1 = r1 - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    n = n1 + n2
    var = n1 * n2 / 12 * ((n + 1) - tie_term / (n * (n - 1)))
    if var <= 0:
        return u1, 1.0
    z = (abs(u1 - mu) - 0.5) / math.sqrt(var)
    p = math.erfc(max(z, 0.0) / math.sqrt(2))
    return u1, min(1.0, p)


def p95(xs: list[float]) -> float:
    return percentile(xs, 95)


# ---------- 원자료 다루기 ----------

def select(rows, **cond):
    return [r for r in rows if all(r[k] == str(v) for k, v in cond.items() if v is not None)]


def split_ok(rows) -> tuple[list[float], int]:
    ok = [float(r["latency_ms"]) for r in rows if r["status"].startswith("2")]
    return ok, len(rows) - len(ok)


def fmt(v: float) -> str:
    return f"{v:,.1f}"


def cmd_compare(a) -> int:
    rows = select(read_rows(a.files), rq=a.rq, scenario=a.scenario, domain=a.domain)
    msa_rows, mono_rows = select(rows, version="msa"), select(rows, version="mono")
    msa, msa_bad = split_ok(msa_rows)
    mono, mono_bad = split_ok(mono_rows)
    if not msa or not mono:
        raise SystemExit(f"비교할 2xx 가 없습니다 (msa {len(msa)}, mono {len(mono)})")

    med_diff = statistics.median(msa) - statistics.median(mono)
    hl = hodges_lehmann(msa, mono)
    ci = bootstrap_ci(msa, mono, statistics.median, b=a.boot, seed=a.seed)
    u, pval = mann_whitney(msa, mono)

    print(f"## {a.rq} / {a.scenario} / {a.domain} — MSA − 독립 앱\n")
    print("| 구조 | 2xx | 그 밖 | 중앙값 ms | p95 ms |")
    print("|---|---:|---:|---:|---:|")
    print(f"| MSA | {len(msa)} | {msa_bad} | {fmt(statistics.median(msa))} | {fmt(p95(msa))} |")
    print(f"| 독립 앱 | {len(mono)} | {mono_bad} | {fmt(statistics.median(mono))} | {fmt(p95(mono))} |")
    print()
    print(f"- 중앙값 차이: **{fmt(med_diff)} ms** (부트스트랩 95% CI {fmt(ci[0])} ~ {fmt(ci[1])}, B={a.boot}, seed={a.seed})")
    print(f"- Hodges-Lehmann 추정량: {fmt(hl)} ms")
    print(f"- Mann-Whitney U = {u:.0f}, p = {pval:.3g} (보조)")

    sets = sorted({r["set"] for r in rows}, key=lambda s: (len(s), s))
    if len(sets) > 1:
        print("\n| 세트 | MSA 중앙값 | 독립 앱 중앙값 | 차이 |")
        print("|---|---:|---:|---:|")
        diffs = []
        for s in sets:
            m, _ = split_ok(select(msa_rows, set=s))
            o, _ = split_ok(select(mono_rows, set=s))
            if m and o:
                d = statistics.median(m) - statistics.median(o)
                diffs.append(d)
                print(f"| {s} | {fmt(statistics.median(m))} | {fmt(statistics.median(o))} | {fmt(d)} |")
        if len(diffs) > 1:
            print(f"\n- 세트별 차이 표준편차: {fmt(statistics.stdev(diffs))} ms")
    return 0


def cmd_increase(a) -> int:
    rows = select(read_rows(a.files), version=a.version, domain=a.domain)
    base, base_bad = split_ok(select(rows, scenario=a.baseline_scenario))
    fault, fault_bad = split_ok(select(rows, scenario=a.fault_scenario))
    if not base or not fault:
        raise SystemExit(f"2xx 가 없습니다 (정상 {len(base)}, 장애 {len(fault)})")
    inc = p95(fault) - p95(base)
    ci = bootstrap_ci(fault, base, p95, b=a.boot, seed=a.seed)
    total_fault = len(fault) + fault_bad
    print(f"## {a.version} / {a.domain}: {a.fault_scenario} − {a.baseline_scenario}\n")
    print(f"- 정상 p95 {fmt(p95(base))} ms (2xx {len(base)}, 그 밖 {base_bad})")
    print(f"- 장애 p95 {fmt(p95(fault))} ms (2xx {len(fault)}, 그 밖 {fault_bad}, 성공률 {len(fault) / total_fault:.1%})")
    print(f"- **p95 증가량 {fmt(inc)} ms** (부트스트랩 95% CI {fmt(ci[0])} ~ {fmt(ci[1])}, B={a.boot}, seed={a.seed})")
    print("- 해석 기준선(100ms·1초, 정상 p95의 50%)은 참고로만 본다 (7절)")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compare", help="MSA vs 독립 앱")
    c.add_argument("files", nargs="+")
    c.add_argument("--rq", required=True)
    c.add_argument("--scenario", required=True)
    c.add_argument("--domain", required=True)

    i = sub.add_parser("increase", help="한 구조 안 p95 증가량")
    i.add_argument("files", nargs="+")
    i.add_argument("--version", required=True)
    i.add_argument("--domain", required=True)
    i.add_argument("--baseline-scenario", required=True)
    i.add_argument("--fault-scenario", required=True)

    for sp in (c, i):
        sp.add_argument("--boot", type=int, default=BOOT_B)
        sp.add_argument("--seed", type=int, default=SEED)

    a = p.parse_args(argv)
    return cmd_compare(a) if a.cmd == "compare" else cmd_increase(a)


if __name__ == "__main__":
    sys.exit(main())
