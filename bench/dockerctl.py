"""측정 PC의 docker · docker compose · git 을 부르는 작은 도우미. preflight.py 와 coalesce_probe.py 가 같이 쓴다.

docker compose 는 부르는 창의 환경 변수(COMPOSE_FILE 등)를 그대로 쓴다.
그래서 docs/handover-infra.md 1-2처럼 COMPOSE_FILE 을 맞춘 창에서, commentengine 체크아웃 폴더를 --workdir 로 주고 돌린다.

명령은 모두 이 모듈의 run 하나로 나간다. 시험(bench/tests)은 run 을 바꿔 끼워 가짜 docker 를 쓴다.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass


@dataclass
class Out:
    code: int
    out: str
    err: str = ""

    @property
    def text(self) -> str:
        return self.out + self.err

    @property
    def ok(self) -> bool:
        return self.code == 0


def run(cmd: list[str], cwd: str | None = None, timeout: float = 180.0) -> Out:
    """명령 하나를 돌린다. 예외를 밖으로 던지지 않는다 (없는 명령 127, 시간 초과 124)."""
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return Out(p.returncode, p.stdout or "", p.stderr or "")
    except FileNotFoundError:
        return Out(127, "", f"{cmd[0]} 를 찾을 수 없습니다")
    except subprocess.TimeoutExpired:
        return Out(124, "", "시간 초과: " + " ".join(cmd))


def compose(args: list[str], workdir: str | None, timeout: float = 180.0) -> Out:
    return run(["docker", "compose", *args], cwd=workdir, timeout=timeout)


def first_line(text: str, limit: int = 120) -> str:
    """오류를 보고서에 적을 때 첫 줄만, 짧게."""
    line = next((s.strip() for s in text.splitlines() if s.strip()), "")
    return line if len(line) <= limit else line[: limit - 1] + "…"


def why(r: Out) -> str:
    """실패한 명령의 이유 한 줄: stderr 가 있으면 그것, 없으면 stdout."""
    return first_line(r.err) or first_line(r.out)


def parse_ps_json(text: str) -> list[dict]:
    """docker compose ps --format json. 버전에 따라 JSON 배열 하나 또는 한 줄에 객체 하나로 나온다."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        return list(json.loads(text))
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            rows.append(json.loads(line))
    return rows


_HEAP = re.compile(r"\bMaxHeapSize\s+:?=\s+(\d+)")


def parse_max_heap(text: str) -> int | None:
    """java -XX:+PrintFlagsFinal -version 출력에서 MaxHeapSize(바이트)."""
    m = _HEAP.search(text)
    return int(m.group(1)) if m else None


def env_map(env_list: list[str] | None) -> dict[str, str]:
    """docker inspect 의 Config.Env ["K=V", …] → dict. 값은 필요한 키만 꺼내 쓰고 통째로 적지 않는다 (공개 레포)."""
    out: dict[str, str] = {}
    for item in env_list or []:
        k, _, v = item.partition("=")
        out[k] = v
    return out


def container_id(service: str, workdir: str | None) -> str | None:
    r = compose(["ps", "-q", service], workdir)
    cid = r.out.strip().splitlines()[0].strip() if r.ok and r.out.strip() else ""
    return cid or None


def inspect(cid: str) -> dict | None:
    r = run(["docker", "inspect", cid])
    if not r.ok:
        return None
    try:
        data = json.loads(r.out)
    except json.JSONDecodeError:
        return None
    return data[0] if isinstance(data, list) and data else None


def git(args: list[str], repo: str) -> str | None:
    r = run(["git", "-C", repo, *args], timeout=30)
    return r.out.strip() if r.ok else None
