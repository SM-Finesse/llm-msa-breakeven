# 측정 스크립트 사용법 (12/19 초안)

측정 조건 고정 문서(초안)의 4~8절을 스크립트로 옮긴 것. **측정 PC 안에서** 돌린다 (2절). 표준 라이브러리만 쓴다 (Python 3.11+).

| 파일 | 하는 일 | 문서 |
|---|---|---|
| `common.py` | 원자료 CSV 열(8절), 측정용 유저 가명, HTTP 한 번 부르기 | 2·8절 |
| `h3_latency.py` | 한 주소에 N번 요청 → 지연·상태를 CSV로. `--concurrency`로 S3 동시 부하 | 4(S3)·5·6절 |
| `warmup_probe.py` | 500회로 워밍업 횟수를 규칙대로 결정 (20회 이동 중앙값이 마지막 100회 중앙값 ±5%, 50 단위 올림, 최소 100) | 6절 |
| `h2_fault.py` | 도메인 API에 일정 부하 → 장애 넣기 → 구간별 기록 + 복구 시간. S6은 `docker events`로 t_down | 4절 |
| `analyze.py` | `compare`: MSA − 독립 앱 중앙값 차이, HL, 부트스트랩 95% CI(10,000회, 시드 20261207), 세트별 차이, Mann-Whitney(보조) · `increase`: p95 증가량 | 7절 |
| `tests/` | 단위·끝-끝 시험 (가짜 서버로 위 스크립트를 실제로 돌림) | |

## 측정용 유저

실제 유저명은 이 레포에 두지 않는다. 가명 대응표 JSON을 레포 밖에 두고 경로만 알려 준다. CSV에는 가명만 남는다.

```powershell
$env:BENCH_USERS = "C:\finesse-private\bench-users.json"   # {"T1": "<실제 이름>", "T2": "<실제 이름>"}
```

## 쓰는 순서 (한 세션)

```powershell
# 0. 예열 (docs/handover-infra.md 1-4)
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

12/19: 12개 시험 통과. 통계 함수(분위수, Mann-Whitney U·p, Hodges-Lehmann)는 numpy·scipy 결과와 같음을 따로 확인했다.
**실제 MSA에 붙여 돌린 적은 아직 없다** (학교 PC 오프라인). 측정 PC에서 처음 돌릴 때 10회 정도로 먼저 확인한다.

## 아직 정할 것

- S3 동시 부하: 같은 유저 동시 요청이 합쳐질 수 있다 (`docs/measure-conditions-diff.md` 확인 필요 1). `--users`에 여러 명을 준다.
- `h2_fault.py` 복구 판정: 지금은 코멘트 경로의 첫 2xx. 대체 문장 200과 정상 문장 200을 가르는 기준이 정해지면 고친다.
- S4 「MODE=error」: test-gen에 없음 (`docs/handover-infra.md` 2절).
- 체스(분야 2)의 경로: Java 체스 칩이 생기면 `/chess/api/...` 경로를 정해 넣는다.
