# 측정 조건과 고정 커밋의 차이 (초안 12/19, 박덕현)

측정 조건 고정 문서 2절의 값과 `ef8bac2` 기본값을 대조했다. 고정 커밋은 고치지 않고 `msa/measure.override.yml`로 덮어쓴다.
덮어쓴 결과는 `docker compose config`로 확인했다 (12/19, 측정 PC가 아닌 환경 — 실제 기동 확인은 측정 PC에서).

| 항목 | 측정 조건 | `ef8bac2` 기본값 | 맞추는 방법 |
|---|---|---|---|
| JVM 힙 | `-Xms512m -Xmx512m` | 지정 없음 (Dockerfile ENTRYPOINT에 힙 옵션 없음 → 컨테이너 메모리의 1/4) | `JAVA_TOOL_OPTIONS` (override) |
| OOM 시 종료 | `-XX:+ExitOnOutOfMemoryError` | 없음 | `JAVA_TOOL_OPTIONS` (override) |
| 컨테이너 메모리 | Java 컨테이너 1g | gateway·엔진·finesse-api 512m, tetris-analytics 768m | `mem_limit: 1g` (override) |
| 자동 재시작 | 안 함 | compose에 `restart` 없음 (= `no`) | 그대로. override에 명시 |
| CPU 제한 | 없음 (코어 수 기록) | 없음 | 그대로 |
| 추적 | 수집 비율 0 | docker 프로필에서 1.0 (`config-repo/application.yml`). 추적 의존성은 gateway·finesse-api·tetris-analytics | `MANAGEMENT_TRACING_SAMPLING_PROBABILITY=0` (override) |
| 통계 캐시 | 6시간 | 10분 (`app.cache.ttl-minutes`) | `APP_CACHE_TTLMINUTES=360` (override) |
| 코멘트 캐시 | 끔 | light·heavy 10분, 1000개 | `LIGHT_CACHE_MAXSIZE=0`, `HEAVY_CACHE_MAXSIZE=0` (override). **같은 유저 동시 요청은 여전히 합쳐질 수 있음** — 아래 확인 필요 1 |
| gateway 응답 제한 | (문서에 없음) | 전역 60초, 경로별 `response-timeout` 없음 (`chips/tetris/gateway.yml`) | 결정 필요. 설계서 8장은 경로별 값을 허용 |

## ef8bac2에 아직 없는 것 (측정 전에 필요)

| 필요한 것 | 측정 조건 문서 | `ef8bac2` 상태 |
|---|---|---|
| S4 「시험 서버 MODE=error」 | 4절 | test-gen에 `MODE` 없음. 있는 것은 `TEXT`, `DELAY_MS`, `FAIL_RATE`(503), `BUSY_LOCK`. 엔진은 503과 다른 5xx를 똑같이 처리하므로(`GenerationClient`, 12/23 확인) `FAIL_RATE=100` 권장. 위성훈 확인 대기 |
| S6 메모리 고갈 주입 (`@Profile("fault")`) | 4절 | 없음 (정한비 `[measure]` 예정) |
| llm-server seed, 칩 난수 시드, 엔진 프롬프트 로그 | 1절 같은 기능 확인 | 없음 (윤세연 `[measure]` 예정) |

## 확인 필요

1. **같은 유저 동시 요청 합치기.** `LightCommentService`는 Caffeine `AsyncCache.get(key, …)`를 쓰고 key는 `유저명@updated_at`이다. 진행 중인 계산은 크기 0이어도 남아 있어, 같은 유저로 동시에 보낸 요청이 엔진 호출 하나로 합쳐질 수 있다. 측정 PC에서 `bench/coalesce_probe.py`로 확인한다: 같은 유저로 동시 10건을 보내 comment-engine 로그의 생성 시도 수를 센다 (test-gen 지연 1초로). test-gen 로그만 세면 안 된다 — 엔진은 생성 서버마다 한 자리(`ServerGate`)라, 합쳐지지 않은 요청도 줄에서 마감되면 test-gen에 닿지 않아 합쳐진 것처럼 보인다. 합쳐지면 S3는 요청마다 다른 측정용 유저를 쓴다.
   - **잠정 결과 (12/23, pc24, 점검용 임시 유저 1명 — 확정 아님): 합쳐진다.** 1건에 엔진 시도 12번, 같은 유저 동시 25건에도 12번 (`results/raw/2026-12-23_pc24_msa_coalesce.jsonl`). 같은 유저로 동시 부하를 걸면 엔진에는 1건만 간다. S3(동시 50~400)는 요청마다 다른 유저가 필요한데 그만큼의 측정용 유저는 없으므로, 측정용 유저로 다시 확인한 뒤 방법을 위성훈이 정한다 (예: 유저 × 시각을 바꾼 키, 합치기를 끄는 `[measure]` 커밋, 동시 수를 유저 수로 제한).
   - **결정 (12/24, 위성훈): 측정 때만 합치기를 끈다.** finesse-api에 `light.cache.coalesce`(기본 true) 스위치를 `[measure]` 커밋으로 넣고, **S3 세션에서 그 분야만** 끈다 (override `LIGHT_CACHE_COALESCE: "${TETRIS_COALESCE:-true}"` · `${CHESS_COALESCE:-true}`, 12/28 측정 조건 문서 2절에 맞춤). `standalone/tetris`에 복사하기 **전에** 넣는다. 체스 칩도 같은 스위치 (정한비). 반영 뒤 `coalesce_probe.py`로 동시 25건 → 엔진 호출 25건분(판정 separate)을 확인한다.
2. **test-gen `BUSY_LOCK=1`.** 실제 llm-server처럼 겹치면 503을 준다. 엔진 `ServerGate`가 서버당 1자리라 보통은 겹치지 않지만, S3 고부하에서 503 우회가 생기는지 로그로 본다.
