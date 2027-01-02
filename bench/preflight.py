"""측정 전 점검: 측정 조건이 실제로 걸렸는지 확인하고, 측정 일지의 「매번 기록할 환경」을 한 번에 남긴다.

무엇을 보나
    1. docker: CPU 수, 전체 메모리
    2. 서비스 상태: docker compose ps 의 모든 서비스가 running 이고 healthy (헬스체크가 없으면 running)
    3. 측정 조건 (msa/measure.override.yml 과 같은 값인지, 실제 컨테이너에서)
       - Java 서비스마다 MaxHeapSize 512MB (컨테이너 안에서 java -XX:+PrintFlagsFinal, 측정 일지와 같은 방법)
       - 메모리 제한 1g, 자동 재시작 없음, JAVA_TOOL_OPTIONS 에 ExitOnOutOfMemoryError, 추적 수집 비율 0
       - finesse-api 코멘트 캐시 크기 0, tetris-analytics 통계 캐시 360분
    4. 기록만: 생성 서버 종류(test-gen 인지), MSA·독립 앱·이 레포의 커밋
    5. 요청 확인: 측정용 유저로 통계·light 코멘트 한 번씩 (예열 겸, handover-infra 1-4)

언제
    측정 세션을 시작할 때 매번. 구현 중 「커밋 단계마다 기동·기능 테스트」에는 --skip-conditions 로 3을 빼고 쓴다.

입력
    --workdir    commentengine(또는 독립 앱) 체크아웃. COMPOSE_FILE 을 맞춘 창에서 돌린다
    --version    msa | mono      --pc   측정 PC 이름 (예: pc24)
    --s3         tetris | chess  S3 세션이면 그 분야 합치기가 꺼져 있는지 본다 (없으면 모두 켜져 있어야 함)
    MEASURE_USERS_FILE  측정용 유저 대응표 (common.py). 없으면 5를 건너뛴다

출력
    화면과 --out 파일(마크다운)에 같은 표. 실제 주소·유저명·환경 변수 전체는 적지 않는다 (공개 레포).
    맨 끝에 측정 일지(docs/measurement-log.md)와 기동 기록(docs/test-log.md)에 붙일 줄을 준다.
    하나라도 실패하면 종료 코드 1.

예 (측정 PC PowerShell, commentengine 을 띄운 창)
    python ..\\llm-msa-breakeven\\bench\\preflight.py --workdir . --version msa --pc pc24 `
        --out ..\\llm-msa-breakeven\\results\\raw\\2026-12-22_pc24_msa_preflight.md
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dockerctl as D  # noqa: E402
from common import Target, call, check_version, load_users  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

# msa/measure.override.yml · mono/measure.override.yml 과 같은 값. 그 파일을 고치면 여기도 고친다 (bench/tests 가 본다).
JAVA_SERVICES_BY_VERSION = {
    "msa": ("gateway", "comment-engine", "finesse-api", "tetris-analytics", "chess-api"),
    "mono": ("gateway", "tetris-app", "tetris-analytics", "chess-app"),
}
JAVA_SERVICES = JAVA_SERVICES_BY_VERSION["msa"]
EXPECT_HEAP_BYTES = 512 * 1024 * 1024
EXPECT_MEM_BYTES = 1024 * 1024 * 1024
EXPECT_JAVA_OPTS = ("-Xms512m", "-Xmx512m", "-XX:+ExitOnOutOfMemoryError")
EXPECT_ENV_ALL = {"MANAGEMENT_TRACING_SAMPLING_PROBABILITY": "0"}
EXPECT_ENV_BY_SERVICE = {
    "finesse-api": {"LIGHT_CACHE_MAXSIZE": "0", "HEAVY_CACHE_MAXSIZE": "0"},
    "tetris-app": {"LIGHT_CACHE_MAXSIZE": "0", "HEAVY_CACHE_MAXSIZE": "0"},
    "tetris-analytics": {"APP_CACHE_TTLMINUTES": "360"},
    "chess-api": {"LIGHT_CACHE_MAXSIZE": "0", "CHESS_STATS_CACHE_TTL": "6h"},
    "chess-app": {"LIGHT_CACHE_MAXSIZE": "0", "CHESS_STATS_CACHE_TTL": "6h"},
}
# 같은 유저 동시 요청 합치기 (light.cache.coalesce). 기본 켬, S3 세션에서 측정 분야만 끈다 (측정 조건 문서 2절·4절).
# override 의 ${TETRIS_COALESCE:-true} · ${CHESS_COALESCE:-true}. --s3 로 끈 분야를 알려 준다.
COALESCE_SERVICES = {"tetris": ("finesse-api", "tetris-app"), "chess": ("chess-api", "chess-app")}


# S6 메모리 고갈 스위치 (엔진 MemoryLeakFault). 엔진이 든 서비스에만 건다 — MSA comment-engine, 독립 앱 두 앱.
# 새는 속도는 override 의 ${S6_LEAK_MB_PER_TICK:-0.2}. 값은 세션마다 바뀔 수 있어 같은지만 본다 (main).
FAULT_SERVICES = ("comment-engine", "tetris-app", "chess-app")
EXPECT_ENV_FAULT = {"SPRING_PROFILES_ACTIVE": "docker,fault", "FAULT_LEAK_TICK_MS": "50"}
FAULT_RATE_ENV = "FAULT_LEAK_MB_PER_TICK"


def expect_coalesce(svc: str, s3: str | None) -> str | None:
    for domain, svcs in COALESCE_SERVICES.items():
        if svc in svcs:
            return "false" if s3 == domain else "true"
    return None


TEST_GEN_SERVICE = "test-gen"
DEFAULT_SMOKE = ("/api/v1/stats/{user}", "/api/v1/comment/{user}?scope=light")

PASS, FAIL, NOTE, SKIP = "통과", "실패", "기록", "건너뜀"


@dataclass
class Check:
    item: str
    result: str
    value: str


def _mb(n: int) -> str:
    return f"{n // (1024 * 1024)} MB"


def check_docker() -> tuple[list[Check], dict]:
    r = D.run(["docker", "info", "--format", "{{.NCPU}} {{.MemTotal}}"])
    if not r.ok:
        return [Check("docker", FAIL, D.why(r) or "docker info 실패")], {}
    parts = r.out.split()
    try:
        ncpu, mem = int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return [Check("docker", FAIL, "docker info 출력을 읽지 못함")], {}
    gib = f"{mem / 1024 ** 3:.1f} GiB"
    return [Check("docker", PASS, f"CPU {ncpu}, 메모리 {gib}")], {"ncpu": ncpu, "mem": gib}


def check_services(workdir: str | None) -> tuple[list[Check], list[str]]:
    r = D.compose(["ps", "-a", "--format", "json"], workdir)
    if not r.ok:
        return [Check("서비스 상태", FAIL, D.why(r) or "docker compose ps 실패")], []
    rows = D.parse_ps_json(r.out)
    if not rows:
        return [Check("서비스 상태", FAIL, "떠 있는 서비스가 없음 (COMPOSE_FILE·--workdir 확인)")], []
    names, bad = [], []
    for row in rows:
        svc = row.get("Service") or row.get("Name") or "?"
        names.append(svc)
        state = (row.get("State") or "").lower()
        health = (row.get("Health") or "").lower()
        if state != "running" or health not in ("", "healthy"):
            bad.append(f"{svc}({state}{'/' + health if health else ''})")
    if bad:
        return [Check("서비스 상태", FAIL, "정상 아님: " + ", ".join(bad))], names
    return [Check("서비스 상태", PASS, f"{len(rows)}개 running/healthy: " + ", ".join(sorted(names)))], names


def check_java_service(svc: str, workdir: str | None, s3: str | None = None,
                       rates: dict[str, str | None] | None = None) -> tuple[list[Check], int | None]:
    cid = D.container_id(svc, workdir)
    if not cid:
        return [Check(f"{svc} 조건", FAIL, "컨테이너가 없음")], None
    info = D.inspect(cid)
    if info is None:
        return [Check(f"{svc} 조건", FAIL, "docker inspect 실패")], None

    problems = []
    host = info.get("HostConfig") or {}
    mem = int(host.get("Memory") or 0)
    if mem != EXPECT_MEM_BYTES:
        problems.append(f"메모리 제한 {_mb(mem) if mem else '없음'} (기대 1g)")
    restart = ((host.get("RestartPolicy") or {}).get("Name") or "no").lower()
    if restart != "no":
        problems.append(f"재시작 정책 {restart} (기대 no)")
    env = D.env_map((info.get("Config") or {}).get("Env"))
    opts = env.get("JAVA_TOOL_OPTIONS", "")
    missing = [o for o in EXPECT_JAVA_OPTS if o not in opts.split()]
    if missing:
        problems.append("JAVA_TOOL_OPTIONS 에 없음: " + " ".join(missing))
    want = {**EXPECT_ENV_ALL, **EXPECT_ENV_BY_SERVICE.get(svc, {})}
    co = expect_coalesce(svc, s3)
    if co is not None:
        want["LIGHT_CACHE_COALESCE"] = co
    rate = None
    if svc in FAULT_SERVICES:
        want.update(EXPECT_ENV_FAULT)
        rate = env.get(FAULT_RATE_ENV)
        if not rate:
            problems.append(f"{FAULT_RATE_ENV} 없음 (S6 새는 속도)")
        if rates is not None:
            rates[svc] = rate
    for k, v in want.items():
        if env.get(k) != v:
            problems.append(f"{k}={env.get(k, '(없음)')} (기대 {v})")
    ok_text = ("메모리 1g, 재시작 no, 추적 0" + (", 캐시" if svc in EXPECT_ENV_BY_SERVICE else "")
               + ("" if co is None else ", 합치기 " + ("끔 (S3)" if co == "false" else "켬"))
               + ("" if rate is None else f", fault {rate}MB/50ms"))
    checks = [Check(f"{svc} 조건", FAIL if problems else PASS, "; ".join(problems) if problems else ok_text)]

    r = D.compose(["exec", "-T", svc, "java", "-XX:+PrintFlagsFinal", "-version"], workdir)
    heap = D.parse_max_heap(r.text)
    if heap is None:
        checks.append(Check(f"{svc} 힙", FAIL, (D.why(r) if not r.ok else "") or "MaxHeapSize 를 읽지 못함"))
    elif heap != EXPECT_HEAP_BYTES:
        checks.append(Check(f"{svc} 힙", FAIL, f"MaxHeapSize {_mb(heap)} (기대 512 MB)"))
    else:
        checks.append(Check(f"{svc} 힙", PASS, "MaxHeapSize 512 MB"))
    return checks, heap


def check_fault_rates(rates: dict[str, str | None]) -> list[Check]:
    """S6 새는 속도가 엔진이 든 서비스끼리 같은지 (독립 앱 두 앱, 또는 MSA 엔진 하나)."""
    got = {s: r for s, r in rates.items() if r}
    if not got:
        return []
    if len(set(got.values())) > 1:
        return [Check("S6 새는 속도", FAIL, "서비스마다 다름: " + ", ".join(f"{s} {r}" for s, r in sorted(got.items())))]
    return [Check("S6 새는 속도", NOTE, f"{next(iter(got.values()))} MB / 50 ms ({', '.join(sorted(got))})")]


def describe_commit(repo: str | None) -> str:
    if not repo:
        return "-"
    short = D.git(["rev-parse", "--short", "HEAD"], repo)
    if not short:
        return "git 아님"
    tag = D.git(["describe", "--tags", "--exact-match"], repo)
    dirty = D.git(["status", "--porcelain", "--untracked-files=no"], repo)
    s = short + (f" ({tag})" if tag else "")
    return s + (" + 커밋 안 한 수정" if dirty else "")


def check_requests(base_url: str, paths: list[str], alias: str | None, timeout: float) -> list[Check]:
    try:
        users = load_users()
    except SystemExit as e:
        return [Check("요청 확인", SKIP, str(e))]
    alias = alias or next(iter(users))
    if alias not in users:
        return [Check("요청 확인", FAIL, f"대응표에 가명 {alias} 가 없음")]
    out = []
    for path in paths:
        t = Target(base_url, path)
        res = call(t.url_for(users[alias]), timeout)
        ok = 200 <= res.status < 300
        val = f"{res.status}, {res.latency_ms:.0f} ms" + (f" ({res.note})" if res.note else "")
        out.append(Check("요청 " + t.label_for(alias), PASS if ok else FAIL, val))
    return out


def render(title: str, checks: list[Check], log_line: str, test_line: str) -> str:
    lines = [f"# {title}", "", "| 항목 | 결과 | 값 |", "|---|---|---|"]
    lines += [f"| {c.item} | {c.result} | {c.value.replace('|', '/')} |" for c in checks]
    failed = [c.item for c in checks if c.result == FAIL]
    lines += ["", "**판정: " + ("통과**" if not failed else f"실패** — {', '.join(failed)}"), "",
              "측정 일지(docs/measurement-log.md) 「매번 기록할 환경」:", "", "    " + log_line, "",
              "기동·기능 테스트 기록(docs/test-log.md) 한 줄:", "", "    " + test_line, ""]
    return "\n".join(lines)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--workdir", default=None, help="commentengine(또는 독립 앱) 체크아웃. 생략하면 지금 폴더")
    p.add_argument("--version", required=True, type=check_version, help="msa | mono")
    p.add_argument("--pc", default="", help="측정 PC 이름 (예: pc24)")
    p.add_argument("--mono-repo", default=None, help="독립 앱 체크아웃 (커밋 기록용, MSA를 잴 때도 적어 둔다)")
    p.add_argument("--msa-repo", default=None, help="MSA 체크아웃 (커밋 기록용, 생략하면 --version msa 일 때 --workdir)")
    p.add_argument("--s3", choices=("tetris", "chess"), default=None, help="S3 세션: 이 분야만 합치기가 꺼져 있어야 함 (TETRIS_COALESCE / CHESS_COALESCE=false)")
    p.add_argument("--java-services", default=None, help="조건을 볼 Java 서비스 (쉼표). 생략하면 --version 에 맞는 목록")
    p.add_argument("--skip-conditions", action="store_true", help="측정 조건(3)을 보지 않는다 (구현 중 기동 확인용)")
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--smoke-path", action="append", default=None, help=f"요청 확인 경로 (여러 번). 기본 {DEFAULT_SMOKE}")
    p.add_argument("--user", default=None, help="요청 확인에 쓸 가명. 생략하면 대응표 첫 번째")
    p.add_argument("--no-requests", action="store_true", help="요청 확인(5)을 건너뛴다")
    p.add_argument("--timeout", type=float, default=130.0)
    p.add_argument("--step", default="", help="기동 기록 줄의 「단계」 칸 (예: C1 체스 칩 엔진 호출)")
    p.add_argument("--out", default=None, help="보고서 마크다운 파일 (덧쓰지 않고 새로 씀)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    workdir = a.workdir
    checks: list[Check] = []

    c, env = check_docker()
    checks += c
    c, services = check_services(workdir)
    checks += c

    heaps: dict[str, int | None] = {}
    java = ([s.strip() for s in a.java_services.split(",") if s.strip()] if a.java_services
            else list(JAVA_SERVICES_BY_VERSION[a.version]))
    if a.skip_conditions:
        checks.append(Check("측정 조건", SKIP, "--skip-conditions"))
    else:
        rates: dict[str, str | None] = {}
        for svc in java:
            c, heaps[svc] = check_java_service(svc, workdir, a.s3, rates)
            checks += c
        checks += check_fault_rates(rates)

    if not services:
        gen, gen_short = "알 수 없음 (서비스 목록 없음)", "?"
    elif TEST_GEN_SERVICE in services:
        gen, gen_short = "test-gen (가짜 생성 서버)", "test-gen"
    else:
        gen, gen_short = "진짜 llm-server (주소는 적지 않음)", "llm-server"
    checks.append(Check("생성 서버", NOTE, gen))
    msa_repo = a.msa_repo or (workdir or "." if a.version == "msa" else None)
    mono_repo = a.mono_repo or (workdir or "." if a.version == "mono" else None)
    msa_c, mono_c, here_c = describe_commit(msa_repo), describe_commit(mono_repo), describe_commit(str(REPO_ROOT))
    checks += [Check("MSA 커밋", NOTE, msa_c), Check("독립 앱 커밋", NOTE, mono_c),
               Check("llm-msa-breakeven 커밋", NOTE, here_c)]

    if a.no_requests:
        checks.append(Check("요청 확인", SKIP, "--no-requests"))
    else:
        checks += check_requests(a.base_url, a.smoke_path or list(DEFAULT_SMOKE), a.user, a.timeout)

    now = datetime.now()
    good_heaps = sum(1 for h in heaps.values() if h == EXPECT_HEAP_BYTES)
    heap_txt = f"MaxHeapSize 512MB 서비스 {good_heaps}/{len(heaps)}" if heaps else "MaxHeapSize 확인 안 함"
    log_line = " · ".join([a.pc or "PC?", f"CPU {env.get('ncpu', '?')}", f"메모리 {env.get('mem', '?')}", heap_txt,
                           f"MSA {msa_c}", f"독립 앱 {mono_c}", f"생성 서버 {gen_short}"])
    failed = any(x.result == FAIL for x in checks)
    boot = next((x.result for x in checks if x.item == "서비스 상태"), FAIL)
    func = [x.result for x in checks if x.item.startswith("요청 ")]
    func_txt = SKIP if not func or func == [SKIP] else (PASS if all(r == PASS for r in func) else FAIL)
    commit = msa_c if a.version == "msa" else mono_c
    out_name = Path(a.out).name if a.out else "-"
    test_line = f"| {now:%m/%d %H:%M} | {a.version} | {commit} | {a.step or '-'} | {boot} | {func_txt} | {out_name} | |"

    title = f"측정 전 점검 — {now:%Y-%m-%d %H:%M} ({a.pc or 'PC?'}, {a.version})"
    report = render(title, checks, log_line, test_line)
    print(report)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(report, encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
