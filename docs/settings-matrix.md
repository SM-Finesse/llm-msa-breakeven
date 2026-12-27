# 설정 대조표

두 구조에 **같은 값**을 걸기 위한 표. MSA 열은 `SM-Finesse/commentengine` `ef8bac2` 기준으로 확인한 값이다.
독립 앱 열은 구현하면서 채운다. 값이 다르면 "차이" 열에 이유를 적는다.

## 타임아웃 (P1)

| 구간 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| Cloudflare Tunnel | 미확인 (12번 cloudflared 또는 대시보드) | | |
| 칩 화면 nginx → gateway (테트리스) | 읽기·쓰기 300초 | | |
| gateway → 칩 API | 연결 3초, 응답 60초(idle 기준) | | |
| finesse-api → tetris-analytics | 연결 3초, 읽기 25초 | | |
| tetris-analytics 통계 마감 | 20초 (TETR.IO 1회 5초) | | |
| finesse-api → 엔진 | 연결 3초, 읽기 45초 | | |
| light 마감 | 통계 끝난 때부터 40초 | | |
| heavy 마감 | 통계 끝난 때부터 60초 | | |
| 엔진 안 마감 | 받은 때 + `deadline_ms` − 300ms | | |
| 엔진 → llm-server | 연결 2초, 1회 호출 10초 | | |
| 체스 chess-api → 엔진 | `deadline_ms` 30초, HTTP 32초 | | |

## 재시도·회로 차단기 (P2)

| 호출 | MSA 재시도 | MSA 회로 차단기 | 독립 앱 | 차이 |
|---|---|---|---|---|
| finesse-api → tetris-analytics | Resilience4j, 총 2회, 1초, 닿지 않을 때만 | 횟수 창 5, 최소 5, 50%, 열림 10초, 반열림 3 (Retry 바깥) | | |
| finesse-api → 엔진 | 같음 | 같음 | | |
| tetris-analytics → TETR.IO 지표 수집 | Resilience4j, 총 3회, 500ms→1000ms, 지터 ±50% | 창 20, 최소 10, 50%, 열림 30초, 반열림 5 (CB 바깥) | | |
| tetris-analytics → TETR.IO 유저 정보 | 직접 구현, 총 3회 | 없음 | | |
| 엔진 → llm-server | 직접 구현, 총 3회, 실패 서버 30초 제외 | 없음 (ServerGate 서버당 1자리) | | |
| chess-api → 엔진 | 없음 | 없음 | | |

## 스레드·자원 (P3, P7)

| 항목 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| CPU 제한 (`cpus`) | 없음 | | |
| JVM 힙 설정 | 없음 (기본값: 계산상 512m 컨테이너 약 127MB, 768m 약 192MB, **실측 필요**) | | |
| 메모리 제한 | gateway 512m, zipkin 1024m, select-screen 64m, 엔진 512m, finesse-api 512m, tetris-analytics 768m, 테트리스 화면 128m, chess-api 256m, 체스 화면 64m | | |
| 측정 PC CPU 코어 수 (docker NCPU) | pc24: 12 (메모리 15.5 GiB, 12/23) | | |

## 캐시 (측정용)

| 항목 | MSA | 독립 앱 | 차이 |
|---|---|---|---|
| 코멘트 캐시 크기 | light·heavy 0 (`LIGHT_CACHE_MAXSIZE`, `HEAVY_CACHE_MAXSIZE`, override) | | |
| 같은 유저 동시 요청 합치기 (`light.cache.coalesce`) | **끔** (`LIGHT_CACHE_COALESCE=false`, override). 스위치는 CommentEngine `[measure][chip-tetris]` 커밋 (12/24 위성훈 결정) | 끔 (테트리스는 이 커밋 뒤에 복사, 체스는 같은 스위치) | |
| 통계 캐시 | 6시간 (테트리스 `APP_CACHE_TTLMINUTES=360`, 체스 `CHESS_STATS_CACHE_TTL=6h`) | 같음 (mono override) | 없음 |
| 측정용 덮어쓰기 파일 | `msa/measure.override.yml` (gateway·comment-engine·finesse-api·tetris-analytics·chess-api) | `mono/measure.override.yml` (gateway·tetris-app·tetris-analytics·chess-app) | 서비스 이름만 다름. 값이 같은지 bench 시험이 확인 |
| gateway 헬스 | UP | comment-engine DOWN 표시 (본체 config-repo 에 엔진 등록) | 앱 응답·측정 영향 없음 (12/27 정한비 확인) |

## MSA에만 있는 구성 요소 (P6)

gateway, zipkin, select-screen. comment-engine과 백엔드 분리(finesse-api + tetris-analytics)를 고정 비용에 넣을지는 연구 정의에 따라 정한다.
