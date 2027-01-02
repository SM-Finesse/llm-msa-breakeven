# 설정 대조표

두 구조에 **같은 값**을 걸기 위한 표. 두 열 모두 `paper-msa` = `paper-mono` = `4cbf487`(12/27)에서 확인한 값이다.
MSA 열은 처음에 `ef8bac2`(12/19)에서 적었고, 1/2 `4cbf487`로 다시 맞췄다. 그 사이 MSA 설정 파일에서 바뀐 것은
체스 칩(Java)과 아래 「측정용 스위치」의 `[measure]` 설정뿐이다 (타임아웃·재시도·회로 차단기·자원 값은 그대로).
값이 다르면 "차이" 열에 이유를 적는다.

## 타임아웃 (P1)

| 구간 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| Cloudflare Tunnel | 미확인 (12번 cloudflared 또는 대시보드) | | |
| 칩 화면 nginx → gateway (테트리스) | 읽기·쓰기 300초 | 같음 (같은 화면) | 없음 |
| gateway → 칩 API | 연결 3초, 응답 60초(idle 기준) | gateway → 앱, 같은 gateway·같은 값 (`standalone/*/gateway.yml` 은 경로만) | 없음 |
| finesse-api → tetris-analytics | 연결 3초, 읽기 25초 | tetris-app → tetris-analytics 연결 3초, 읽기 25초 | 없음 |
| tetris-analytics 통계 마감 | 20초 (TETR.IO 1회 5초) | 같은 서비스 그대로 | 없음 |
| finesse-api → 엔진 | 연결 3초, 읽기 45초 | 없음 (같은 프로세스 메서드 호출) | 구조 차이 그 자체 |
| light 마감 | 통계 끝난 때부터 40초 | 40초 | 없음 |
| heavy 마감 | 통계 끝난 때부터 60초 | 60초 | 없음 |
| 엔진 안 마감 | 받은 때 + `deadline_ms` − 300ms | 같은 코드 (엔진 복사본, check-copy 통과) | 없음 |
| 엔진 → llm-server | 연결 2초, 1회 호출 10초 | 같음 (`comment-engine.yml` 복사본) | 없음 |
| 체스 chess-api → 엔진 | `deadline_ms` 30초, HTTP 연결 3초·응답 35초 (Java 칩, 12/27) | chess-app 안 메서드 호출, 마감 30초 | 엔진 HTTP 구간 없음 (구조 차이) |

## 재시도·회로 차단기 (P2)

| 호출 | MSA 재시도 | MSA 회로 차단기 | 독립 앱 | 차이 |
|---|---|---|---|---|
| finesse-api → tetris-analytics | Resilience4j, 총 2회, 1초, 닿지 않을 때만 | 횟수 창 5, 최소 5, 50%, 열림 10초, 반열림 3 (Retry 바깥) | tetris-app → tetris-analytics 같은 값 | 없음 |
| finesse-api → 엔진 | 같음 | 같음 | 없음 (메서드 호출이라 재시도·회로 없음) | 구조 차이 (12/27 정한비, 연구계획서대로 칩→엔진 구간만 뺌) |
| tetris-analytics → TETR.IO 지표 수집 | Resilience4j, 총 3회, 500ms→1000ms, 지터 ±50% | 창 20, 최소 10, 50%, 열림 30초, 반열림 5 (CB 바깥) | 같은 서비스 그대로 | 없음 |
| tetris-analytics → TETR.IO 유저 정보 | 직접 구현, 총 3회 | 없음 | 같은 서비스 그대로 | 없음 |
| 엔진 → llm-server | 직접 구현, 총 3회, 실패 서버 30초 제외 | 없음 (ServerGate 서버당 1자리) | 같은 코드. 단 앱마다 ServerGate가 따로 있음 | 독립 앱 2개면 서버당 자리가 앱마다 1개 (S7에서 보는 것) |
| chess-api → 엔진 | Resilience4j, 총 2회, 1초, 닿지 않을 때만 (Java 칩, 테트리스와 같은 값) | 테트리스와 같은 값 | 없음 (메서드 호출) | 구조 차이 |

## 스레드·자원 (P3, P7)

| 항목 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| CPU 제한 (`cpus`) | 없음 | 없음 | 없음 |
| JVM 힙 설정 | 측정 때 모든 Java 512m 고정 (`msa/measure.override.yml`). 기본은 없음 | 측정 때 512m 고정 (`mono/measure.override.yml`) | 없음. 12/27 pc24 MaxHeapSize 512MB 확인 (MSA 5/5, 독립 앱 4/4) |
| 메모리 제한 | 측정 때 Java 전부 1g (override). 기본: gateway 512m, 엔진 512m, finesse-api 512m, tetris-analytics 768m, chess-api 512m | 측정 때 Java 전부 1g. 기본: tetris-app 512m, tetris-analytics 768m, chess-app 512m | 측정 값 없음. 기본 값은 앱이 엔진을 품어도 512m 그대로 |
| 측정 PC CPU 코어 수 (docker NCPU) | pc24: 12 (메모리 15.5 GiB, 12/23) | 같은 PC | 없음 |

## 캐시 (측정용)

| 항목 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| 코멘트 캐시 크기 | light·heavy 0 (`LIGHT_CACHE_MAXSIZE`, `HEAVY_CACHE_MAXSIZE`, override). 체스도 `LIGHT_CACHE_MAXSIZE=0` | 같음 (mono override) | 없음 |
| 같은 유저 동시 요청 합치기 (`light.cache.coalesce`) | **기본 켬, S3 세션에서 측정 분야만 끔** (`TETRIS_COALESCE` / `CHESS_COALESCE=false`, override). 스위치는 CommentEngine `[measure]` 커밋 (12/24 위성훈 결정) | 같음 (같은 변수, 테트리스는 스위치 커밋 뒤에 복사, 체스는 같은 스위치) | 없음. 실제로 꺼지는지(25→25)는 측정용 유저로 확인 예정 |
| 통계 캐시 | 6시간 (테트리스 `APP_CACHE_TTLMINUTES=360`, 체스 `CHESS_STATS_CACHE_TTL=6h`) | 같음 (mono override) | 없음 |
| 측정용 덮어쓰기 파일 | `msa/measure.override.yml` (gateway·comment-engine·finesse-api·tetris-analytics·chess-api) | `mono/measure.override.yml` (gateway·tetris-app·tetris-analytics·chess-app) | 서비스 이름만 다름. 값이 같은지 bench 시험이 확인 |
| gateway 헬스 | UP | comment-engine DOWN 표시 (본체 config-repo 에 엔진 등록) | 앱 응답·측정 영향 없음 (12/27 정한비 확인) |

## 측정용 스위치 (`[measure]`, 운영 기본은 모두 꺼짐)

| 항목 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| 생성 서버 seed 칸 (`engine.measure.seed`) | comment-engine `ENGINE_MEASURE_SEED` (비면 끔, `docker-compose.yml`) | tetris-app·chess-app 같은 변수 (`standalone/*/compose.yml`) | 없음. 실제 LLM 세션에서 같은 정수를 준다. llm-server는 Finesse #48(`a18dd57`) 이후여야 받는다 |
| 프롬프트 로그 (`engine.measure.log-prompts`, 로거 `measure.prompt`) | comment-engine `ENGINE_LOG_PROMPTS` (기본 false) | tetris-app·chess-app 같은 변수 | 없음 |
| 비교 표현 씨앗 (`measure.seed`, 테트리스만) | finesse-api `MEASURE_SEED` (비면 끔, `chips/tetris/compose.yml`) | tetris-app 같은 변수 | 없음. 체스 칩에는 이 설정이 없다 (두 구조 같음) |
| 같은 유저 동시 요청 합치기 (`light.cache.coalesce`) | 위 「캐시」 표 | 〃 | 없음 |
| S6 메모리 고갈 스위치 (`@Profile("fault")`, `MemoryLeakFault`) | comment-engine: override 에 `SPRING_PROFILES_ACTIVE=docker,fault`, `FAULT_LEAK_MB_PER_TICK=${S6_LEAK_MB_PER_TICK:-0.2}`, `FAULT_LEAK_TICK_MS=50` | tetris-app·chess-app 같은 값 (mono override) | 없음. 코드는 세 곳이 같은 파일 (check-copy 통과). 켜 두기만 하면 메모리를 붙잡지 않는다 (`POST /fault/memory-leak` 로 켬). preflight가 세 값과 두 앱의 속도가 같은지 본다 |

## MSA에만 있는 구성 요소 (P6)

gateway, zipkin, select-screen. comment-engine과 백엔드 분리(finesse-api + tetris-analytics)를 고정 비용에 넣을지는 연구 정의에 따라 정한다.
