# 기동·기능 테스트 기록

구현 중 커밋 단계마다 한 줄 (작업안내 「커밋 단계마다 기동·기능 테스트 기록」). 측정 세션은 `measurement-log.md`에 적는다.

줄은 `bench/preflight.py`가 보고서 맨 끝에 만들어 준다. 그대로 붙이고 「기록」 칸에 이름만 적는다.

```powershell
# 띄운 창에서 (commentengine 또는 독립 앱 폴더)
python ..\llm-msa-breakeven\bench\preflight.py --workdir . --version msa --skip-conditions --step "C1 체스 칩 엔진 호출" `
    --out ..\llm-msa-breakeven\results\raw\2026-12-23_local_msa_preflight.md
```

- 기동: `docker compose ps`의 모든 서비스가 running/healthy
- 기능: 측정용 유저로 통계·light 코멘트가 2xx (`MEASURE_USERS_FILE`이 없으면 「건너뜀」)
- `--skip-conditions`: 구현 중에는 측정용 덮어쓰기(힙·추적·캐시)를 안 걸었을 수 있어 그 확인을 뺀다
- 실패면 보고서에 이유가 있다. 고친 뒤 다시 돌려 새 줄을 적는다 (실패 줄도 지우지 않는다)

| 일시 | 구조 | 커밋 | 단계 | 기동 | 기능 | 점검 파일 | 기록 |
|---|---|---|---|---|---|---|---|
| 12/23 20:36 | msa | ef8bac2 (h1-chess-before) | 측정 PC 첫 기동 | 실패 | 건너뜀 | (덮어씀) | 박덕현 — 2주 전 체스 컨테이너(exited)가 남아 있었음. `docker rm` 후 다시 |
| 12/23 20:38 | msa | ef8bac2 (h1-chess-before) | 측정 PC 첫 기동 | 통과 | 통과 | 2026-12-23_pc24_msa_preflight.md | 박덕현 |
| 12/27 21:19 | msa | 4cbf487 (paper-msa) | 두 칩 + 측정 덮어쓰기 | 조건 통과 (상태는 기동 중이라 실패) | 건너뜀 | — | 박덕현 — 유저 파일 전이라 `--no-requests` |
| 12/27 21:21 | mono | 4cbf487 (paper-mono) | 두 앱 + mono 덮어쓰기 | 통과 | 건너뜀 | — | 박덕현 — 유저 파일 전이라 `--no-requests` |
