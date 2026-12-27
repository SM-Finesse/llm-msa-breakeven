# 측정 스크립트 사용법 (12/19 초안)

측정 조건 고정 문서(초안)의 4~8절을 스크립트로 옮긴 것. **측정 PC 안에서** 돌린다 (2절). 표준 라이브러리만 쓴다 (Python 3.11+).

| 파일 | 하는 일 | 문서 |
|---|---|---|
| `common.py` | 원자료 CSV 열(8절), 측정용 유저 가명, HTTP 한 번 부르기 | 2·8절 |
| `h3_latency.py` | 한 주소에 N번 요청 → 지연·상태를 CSV로. `--concurrency`로 S3 동시 부하 | 4(S3)·5·6절 |
| `warmup_probe.py` | 500회로 워밍업 횟수를 규칙대로 결정 (20회 이동 중앙값이 마지막 100회 중앙값 ±5%, 50 단위 올림, 최소 100) | 6절 |
| `h2_fault.py` | 도메인 API에 일정 부하 → 장애 넣기 → 구간별 기록 + 복구 시간. S6은 `docker events`로 t_down | 4절 |
| `analyze.py` | `compare`: MSA − 독립 앱 중앙값 차이, HL, 부트스트랩 95% CI(10,000회, 시드 20261207), 세트별 차이, Mann-Whitney(보조) · `increase`: p95 증가량 | 7절 |
| `preflight.py` | 측정 전 점검: 서비스 healthy, 측정 조건이 실제 컨테이너에 걸렸는지(힙·메모리·재시작·추적·캐시), 측정 일지의 「매번 기록할 환경」, 통계·코멘트 한 번씩. `--skip-conditions`로 구현 중 기동 기록(`docs/test-log.md`) | 2절, 측정 일지 |
| `coalesce_probe.py` | 같은 유저 동시 요청이 엔진 호출 하나로 합쳐지는지 (엔진 생성 시도 수를 셈). test-gen 지연 1초로 돌린다 | 4(S3)절, 확인 필요 1 |
| `dockerctl.py` | 위 두 스크립트가 docker·git 을 부르는 도우미 | |
| `tests/` | 단위·끝-끝 시험 (가짜 서버·가짜 docker로 위 스크립트를 실제로 돌림) | |

## 측정용 유저

실제 유저명은 이 레포에 두지 않는다. 가명 대응표 JSON은 위성훈이 측정 PC의 저장소 밖 경로에 두고, 스크립트는 `MEASURE_USERS_FILE`로 읽는다. 가명은 테트리스 `T01~`, 체스 `C01~`. 로그·CSV에는 가명만 남긴다 (시험에 쓴 다른 계정명도 남기지 않는다).

```powershell
$env:MEASURE_USERS_FILE = "<저장소 밖 경로>\measure-users.json"   # {"T01": "<실제 이름>", "C01": "<실제 이름>"}. 파일은 위성훈이 측정 PC에 둔다
```

## 쓰는 순서 (한 세션)

```powershell
# 0. 측정 전 점검 + 예열 (실패가 하나라도 있으면 측정하지 않는다)
python bench/preflight.py --workdir <commentengine 폴더> --version msa --pc <PC> --out results/raw/<날짜>_<PC>_msa_preflight.md
#    S3 전에 한 번: 같은 유저 동시 요청이 합쳐지는지 (test-gen 지연 1초로 띄운 뒤)
python bench/coalesce_probe.py --workdir <commentengine 폴더> --version msa --out results/raw/<날짜>_<PC>_msa_coalesce.jsonl
# 1. 워밍업 횟수 결정 (12/20 시범에서 한 번, 구조·분야마다)
python bench/warmup_probe.py --live --version msa --domain tetris --path "/api/v1/comment/{user}?scope=light" --out results/raw/<날짜>_<PC>_msa_warmup.csv
# 2. 지연 본측정: 워밍업 → 100회, MSA·독립 앱 교대 3세트
python bench/h3_latency.py --version msa --rq rq3 --scenario latency --domain tetris --set 1 --path "/api/v1/comment/{user}?scope=light" --warmup <결정값> --n 100 --out results/raw/<날짜>_<PC>_rq3.csv
# 3. 분석
python bench/analyze.py compare results/raw/<날짜>_<PC>_rq3.csv --rq rq3 --scenario latency --domain tetris
```

## 시험

```powershell
python -I -m unittest discover -s bench/tests -v
```

12/20: `preflight.py`·`coalesce_probe.py` 시험을 더해 26개 통과 (Python 3.11·3.13). PR마다 CI 「bench 시험」 잡이 같은 명령을 돌린다.
12/19: 12개 시험 통과. 통계 함수(분위수, Mann-Whitney U·p, Hodges-Lehmann)는 numpy·scipy 결과와 같음을 따로 확인했다.
12/23: pc24에서 `preflight.py` 통과, `coalesce_probe.py` 판정 merged. 다른 스크립트는 실제 MSA에 아직 안 붙였다. 처음 돌릴 때 10회 정도로 먼저 확인한다.

## 아직 정할 것

- S3 동시 부하: 합치기는 **기본 켬**, S3 세션에서 측정 분야만 끈다 (측정 조건 문서 2절·4절).
  ```powershell
  $env:TETRIS_COALESCE = "false"     # 체스 S3면 $env:CHESS_COALESCE
  docker compose up -d                  # 바뀐 서비스만 다시 만든다
  python ..\llm-msa-breakeven\bench\preflight.py --workdir . --version msa --pc pc24 --s3 tetris
  python ..\llm-msa-breakeven\bench\coalesce_probe.py --workdir . --version msa   # 판정 separate 여야 함
  # S3 끝나면
  Remove-Item Env:TETRIS_COALESCE; docker compose up -d
  ```
- `h2_fault.py` 복구 판정: 지금은 코멘트 경로의 첫 2xx. 대체 문장 200과 정상 문장 200을 가르는 기준이 정해지면 고친다.
- S4 「MODE=error」: test-gen에 없음 (`docs/handover-infra.md` 2절).
- 체스(분야 2)의 경로: Java 체스 칩이 생기면 `/chess/api/...` 경로를 정해 넣는다.
