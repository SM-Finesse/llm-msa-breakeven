"""같은 유저의 동시 light 요청이 엔진 호출 하나로 합쳐지는지 본다 (docs/measure-conditions-diff.md 확인 필요 1).

어떻게
    comment-engine 로그에서 생성 시도 줄(GenerationClient 의 "… (try N)", "… -> 422 …")을 센다.
    합치기는 finesse-api 에서 엔진을 부르기 전에 일어나므로, 엔진 쪽 시도 수를 보면 된다.
    test-gen 로그(<- /v1/generate ->)가 아니라 엔진 로그를 세는 이유: 엔진은 생성 서버마다 한 자리(ServerGate)라
    합쳐지지 않은 요청이 줄에서 마감되면 test-gen 에는 닿지 않는다. 엔진 로그에는 「줄에서 마감 (try N)」으로 남는다.

    1) 같은 유저로 1건 (예열 겸)  2) 1건 더 → K = 2)에서 늘어난 시도 수
       코멘트 캐시가 꺼져 있으면 K > 0 이다. 0이면 캐시가 켜진 것 → 합치기는 판단할 수 없다.
    3) 같은 유저로 동시에 N건 → M.  M 이 K 쯤이면 「합쳐짐」, N 이상이면 「안 합쳐짐」.
    줄 수는 앞뒤로 전부 세어 뺀다 (측정 PC 시계와 Docker 시계가 어긋나도 맞게).

    엔진 호출이 짧으면 동시 요청이 서로 겹치지 않아 「안 합쳐짐」으로 보일 수 있다.
    그래서 test-gen 지연을 1초 이상으로 두고 돌린다. 지연이 0.5초 미만이면 「안 합쳐짐」을 「애매」로 낮춘다.

언제
    측정 세션 전, 다른 부하가 없을 때. test-gen 으로 띄웠을 때만. MSA·독립 앱 각각 한 번.

    $env:TEST_GEN_DELAY_MS = "1000"; docker compose up -d test-gen     # 먼저 (docs/handover-infra.md 2절)
    python ..\\llm-msa-breakeven\\bench\\coalesce_probe.py --workdir . --version msa `
        --out ..\\llm-msa-breakeven\\results\\raw\\2026-12-22_pc24_msa_coalesce.jsonl
    Remove-Item Env:TEST_GEN_DELAY_MS; docker compose up -d test-gen   # 되돌리기

입력
    --workdir         commentengine(또는 독립 앱) 체크아웃. COMPOSE_FILE 을 맞춘 창에서 돌린다
    --user            측정용 유저 가명 하나 (MEASURE_USERS_FILE 대응표). 생략하면 첫 번째
    --n               동시 요청 수 (기본 10. K 의 2배 이하이면 2K+1 로 올린다)
    --engine-service  생성 시도 로그를 남기는 서비스 (MSA: comment-engine, 독립 앱: 엔진을 넣은 앱)

출력
    화면에 K, M, 판정. --out 을 주면 JSON 한 줄을 덧붙인다 (가명과 수만. 로그 줄·주소·실제 이름은 적지 않는다).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dockerctl as D  # noqa: E402
from common import Target, call, check_version, load_users, now_iso  # noqa: E402

MARKER = "<- /v1/generate ->"                               # test-gen 이 받은 요청
ENGINE_ATTEMPT = re.compile(r"try \d+\)\s*$| -> 422 ")      # GenerationClient 생성 시도 (200·503·시간 초과·줄에서 마감 …)
MIN_DELAY_MS = 500


def log_lines(service: str, workdir: str | None) -> list[str]:
    r = D.compose(["logs", "--no-color", "--no-log-prefix", service], workdir, timeout=120)
    if not r.ok:
        raise SystemExit(f"{service} 로그를 읽지 못했습니다: {D.why(r)}")
    return [ln.rstrip() for ln in r.out.splitlines()]


def new_lines(before: list[str], after: list[str], service: str) -> list[str]:
    if len(after) < len(before) or after[: len(before)] != before:
        raise SystemExit(f"측정 중에 {service} 로그가 처음부터 다시 시작됐습니다 (재시작?). 다시 돌려 주세요.")
    return after[len(before):]


def engine_attempts(lines: list[str]) -> int:
    return sum(1 for ln in lines if ENGINE_ATTEMPT.search(ln))


def kinds(lines: list[str]) -> dict[str, int]:
    """test-gen 로그 줄을 결과별로 센다: 200, 503 (BUSY_LOCK), 503 (FAIL_RATE), 422 …"""
    c: Counter[str] = Counter()
    for ln in lines:
        if MARKER not in ln:
            continue
        rest = ln.split(MARKER, 1)[1].strip()
        code, _, tail = rest.partition(" ")
        c[f"503 {tail.strip()}" if code == "503" and tail.strip() else code] += 1
    return dict(c)


def judge(k_first: int, k: int, m: int, n: int, delay_ms: int | None) -> tuple[str, str]:
    """(판정 코드, 설명). k_first: 1번째 1건, k: 2번째 1건, m: 동시 n건 — 모두 엔진 생성 시도 수."""
    if k_first == 0 and k == 0:
        return "unknown", "엔진 생성 시도가 안 잡혔다. 코멘트 요청이 200인지, --engine-service 가 맞는지 확인"
    if k == 0:
        return "cache-on", "두 번째 1건이 엔진을 부르지 않았다 → 코멘트 캐시가 켜져 있다 (measure.override.yml 확인). 합치기는 판단 불가"
    if m <= k * 1.5 + 0.5 and m < n:
        return "merged", (f"동시 {n}건에 엔진 시도 {m}번 (1건이면 {k}번) → 합쳐진다. "
                          "S3 같은 동시 부하는 요청마다 다른 측정용 유저를 써야 한다")
    if m >= n:
        if delay_ms is not None and delay_ms < MIN_DELAY_MS:
            return "unclear", (f"동시 {n}건에 엔진 시도 {m}번이지만 test-gen 지연이 {delay_ms}ms 라 요청이 겹치지 않았을 수 있다. "
                               "TEST_GEN_DELAY_MS=1000 으로 test-gen 을 다시 띄우고 돌린다")
        return "separate", (f"동시 {n}건에 엔진 시도 {m}번 (1건이면 {k}번) → 합쳐지지 않는다. "
                            "같은 유저로 동시 부하를 걸어도 된다")
    return "unclear", f"동시 {n}건에 엔진 시도 {m}번 (1건이면 {k}번). 일부만 합쳐졌을 수 있다 → 엔진 로그를 직접 본다"


def read_test_gen_delay(service: str, workdir: str | None) -> int | None:
    cid = D.container_id(service, workdir)
    info = D.inspect(cid) if cid else None
    if not info:
        return None
    v = D.env_map((info.get("Config") or {}).get("Env")).get("DELAY_MS", "0")
    try:
        return int(v or 0)
    except ValueError:
        return None


def fire_together(url: str, n: int, timeout: float) -> list[int]:
    barrier = threading.Barrier(n)

    def one(_):
        barrier.wait()
        return call(url, timeout).status

    with ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(one, range(n)))


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--workdir", default=None)
    p.add_argument("--version", required=True, type=check_version)
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--path", default="/api/v1/comment/{user}?scope=light")
    p.add_argument("--user", default=None, help="가명 하나. 생략하면 대응표 첫 번째")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--engine-service", default="comment-engine")
    p.add_argument("--test-gen-service", default="test-gen")
    p.add_argument("--settle", type=float, default=2.0, help="요청이 끝난 뒤 로그를 세기 전에 기다리는 초")
    p.add_argument("--timeout", type=float, default=130.0)
    p.add_argument("--out", default=None, help="JSON 한 줄을 덧붙일 파일")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    users = load_users()
    alias = a.user or next(iter(users))
    if alias not in users:
        raise SystemExit(f"대응표에 가명 {alias} 가 없습니다")
    target = Target(a.base_url, a.path)
    url, label = target.url_for(users[alias]), target.label_for(alias)
    delay = read_test_gen_delay(a.test_gen_service, a.workdir)
    if delay is not None and delay < MIN_DELAY_MS:
        print(f"주의: test-gen 지연이 {delay}ms 입니다. 1000 이상으로 띄워야 「안 합쳐짐」을 믿을 수 있습니다 (맨 위 설명).")

    def measure(action):
        eb, gb = log_lines(a.engine_service, a.workdir), log_lines(a.test_gen_service, a.workdir)
        result = action()
        time.sleep(a.settle)
        ea, ga = log_lines(a.engine_service, a.workdir), log_lines(a.test_gen_service, a.workdir)
        return engine_attempts(new_lines(eb, ea, a.engine_service)), kinds(new_lines(gb, ga, a.test_gen_service)), result

    k1, g1, s1 = measure(lambda: call(url, a.timeout).status)
    k, g2, s2 = measure(lambda: call(url, a.timeout).status)
    n = a.n
    if k and n <= 2 * k:
        n = 2 * k + 1
        print(f"1건에 엔진 시도가 {k}번이라 동시 요청 수를 {n}으로 올립니다.")
    m, g3, statuses = measure(lambda: fire_together(url, n, a.timeout))
    verdict, text = judge(k1, k, m, n, delay)

    print(f"경로 {label} · test-gen 지연 {delay if delay is not None else '?'}ms")
    print(f"1건 (예열)  상태 {s1}, 엔진 시도 {k1}번, test-gen {g1}")
    print(f"1건         상태 {s2}, 엔진 시도 {k}번, test-gen {g2}")
    print(f"동시 {n}건   상태 {dict(Counter(statuses))}, 엔진 시도 {m}번, test-gen {g3}")
    print(f"판정: {verdict} — {text}")

    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        rec = {"timestamp": now_iso(), "version": a.version, "path": label, "test_gen_delay_ms": delay,
               "single_first": k1, "single": k, "concurrent_n": n, "concurrent": m,
               "statuses": dict(Counter(map(str, statuses))), "test_gen_kinds": g3, "verdict": verdict}
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
