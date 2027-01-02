# 인프라 인수인계 — 측정 실행 절차 (초안)

**작성** 2026-12-19 박덕현 → **받는 사람** 위성훈 (측정 리드, 12/21 이후 재태그 담당)
**기준** 비교 대상 MSA `SM-Finesse/commentengine` `ef8bac2` · 측정 조건 고정 문서(초안) · 작업안내_박덕현

작업안내가 요구한 다섯 가지(실행 절차, 시험 서버 모드 전환, S6 주입, 수동 재시작, 재태그)를 적는다.
명령은 측정 PC의 PowerShell 기준이고, 같은 줄이 Git Bash에서도 돈다. **실제 서버 주소는 이 레포에 적지 않는다** (공개 레포). 주소 대신 `<11번 주소>`처럼 쓴다.

> 12/23 pc24에서 1-1 ~ 1-3 절차를 그대로 돌려 `bench/preflight.py`가 통과했다 (`results/raw/2026-12-23_pc24_msa_preflight.md`). 처음 띄울 때 2주 전 체스 컨테이너(exited)가 남아 있어 서비스 상태가 실패했으므로, 이전 컨테이너가 있으면 `docker compose ps -a`로 보고 지운 뒤 띄운다.

---

## 0. 먼저 알아 둘 것

| 항목 | 값 |
|---|---|
| 밖으로 여는 포트 | gateway 8080, Zipkin 9411, 서비스 선택 화면 8090, 테트리스 화면 8088 (체스 칩을 꽂으면 체스 화면 8089) |
| 밖으로 열지 않는 것 | comment-engine(7001), finesse-api(8092), tetris-analytics(7002), 각 서비스의 관리 포트(4004) |
| 칩 꽂기 | commentengine 레포 루트 `.env`의 `COMPOSE_FILE` 목록 (기본: 본체 + 테트리스 칩 + test-gen) |
| 생성 서버 | 기본은 시험용 test-gen(`http://test-gen:9200`). 진짜 llm-server는 `ENGINE_SERVERS` |
| 자동 재시작 | compose에 `restart`가 없다 = 죽으면 그대로 멈춘다 (측정 조건과 같음) |
| 측정용 덮어쓰기 | 이 레포 `msa/measure.override.yml` (힙, 메모리, 추적 0, 캐시) |

---

## 1. 실행 절차

### 1-1. 비교 대상 받기 (처음 한 번)

```powershell
git clone https://github.com/SM-Finesse/commentengine.git commentengine
cd commentengine
git checkout paper-msa        # = paper-mono = 4cbf487 (12/27). 두 구조가 한 커밋에 같이 있다
git -C ..\llm-msa-breakeven pull
```

### 1-2. 빌드하고 띄우기 (측정용)

```powershell
cd commentengine
.\gradlew build -x test

# 측정용 덮어쓰기를 붙인다 (.env의 COMPOSE_FILE을 고치지 않고 이 창에서만). 두 칩·두 앱을 다 띄운다
# MSA
$env:COMPOSE_FILE = "docker-compose.yml:chips/tetris/compose.yml:chips/chess/compose.yml:e2e/test-gen/compose.yml:../llm-msa-breakeven/msa/measure.override.yml"
# 독립 앱 (MSA를 내린 뒤에. 같은 경로를 쓰므로 동시에 띄우지 않는다)
# $env:COMPOSE_FILE = "docker-compose.yml:e2e/test-gen/compose.yml:standalone/tetris/compose.yml:standalone/chess/compose.yml:../llm-msa-breakeven/mono/measure.override.yml"
docker compose config --quiet   # 설정이 합쳐지는지 먼저 확인 (아무것도 안 나오면 정상)
docker compose up -d --build
```

- 구조를 바꿀 때: `docker compose down` → `$env:COMPOSE_FILE` 바꾸기 → `up -d --build` → 워밍업 다시.
- 독립 앱으로 띄우면 gateway 헬스에 comment-engine 이 DOWN으로 보인다 (본체 config-repo 에 엔진이 있음). 앱 응답·측정에는 영향 없음, 설정 대조표에 차이로 적음 (12/27).

- 덮어쓰기 경로는 commentengine 폴더 기준이다. 두 레포를 나란히 받았다고 가정했다. 다르면 경로만 바꾼다.
- PowerShell에서 `:`로 이은 목록이 깨지면 `.env`의 `COMPOSE_PATH_SEPARATOR=:` 줄이 있는지 본다.

### 1-3. 떴는지 확인

```powershell
docker compose ps                                     # STATUS가 전부 healthy (test-gen은 처음에 20초쯤 걸림)
docker compose exec finesse-api java -XX:+PrintFlagsFinal -version | Select-String MaxHeapSize
docker info --format "{{.NCPU}}"                      # 측정 조건 기록지에 적는다
```

- `MaxHeapSize`가 536870912(512MB)이면 덮어쓰기가 들어간 것이다. `Picked up JAVA_TOOL_OPTIONS` 줄이 같이 나오는 게 정상이다.
- 위 확인과 측정 일지의 「매번 기록할 환경」은 `bench/preflight.py`가 한 번에 한다 (Java 서비스 4개 힙·메모리·재시작·추적·캐시, 통계·코멘트 한 번씩):

  ```powershell
  python ..\llm-msa-breakeven\bench\preflight.py --workdir . --version msa --pc pc24 --out ..\llm-msa-breakeven\results\raw\2026-12-22_pc24_msa_preflight.md
  ```
- 서비스 헬스는 관리 포트(4004)라 밖에서 안 보인다. `docker compose ps`의 healthy만 본다.

### 1-4. 요청 한 번 보내 보기

```powershell
curl.exe -s -o NUL -w "%{http_code} %{time_total}\n" http://localhost:8080/api/v1/stats/<측정용 유저>
curl.exe -s -o NUL -w "%{http_code} %{time_total}\n" "http://localhost:8080/api/v1/comment/<측정용 유저>?scope=light"
```

- 이 두 줄이 예열이기도 하다 (측정 조건 2절: 세션 시작 때 측정용 유저 조회). 통계 캐시가 6시간이라 세션 동안 TETR.IO를 다시 부르지 않는다.
- 예열이 실패하면(5xx) 세션을 미룬다.

### 1-5. 내리기

```powershell
docker compose down          # 컨테이너와 네트워크만 지운다. 이미지는 남는다
```

두 구조를 **동시에 띄우지 않는다** (같은 포트). MSA를 내린 뒤 독립 앱을 띄운다.

---

## 2. 시험 서버(test-gen) 모드 전환

test-gen은 모델 없이 `POST /v1/generate`에 답하는 가짜 생성 서버다 (`e2e/test-gen/TestGenServer.java`).

| 바꾸는 것 | 환경 변수 (띄우는 창에서) | 하는 일 |
|---|---|---|
| 지연 (S3) | `TEST_GEN_DELAY_MS` | 모든 요청을 이만큼 늦게 답함 |
| 실패 비율 | `TEST_GEN_FAIL_RATE` (0~100) | 이 비율만큼 503 → 엔진이 다른 서버로 넘김 |
| 돌려줄 문장 | `TEXT` | 기본 문장은 영어가 섞여 엔진 검사에서 떨어진다 → 칩이 대체 문장으로 200. 엔진 문장이 통과하는 걸 보려면 40~60자 한글 문장 |
| 겹침 막기 | `BUSY_LOCK=1` (compose에 고정) | 실제 llm-server처럼 서버당 한 번에 하나, 겹치면 503 |

바꾼 값은 test-gen만 다시 띄우면 된다 (다른 서비스는 그대로).

```powershell
$env:TEST_GEN_DELAY_MS = "5000"     # S3 5초
docker compose up -d test-gen
# 되돌리기
Remove-Item Env:TEST_GEN_DELAY_MS
docker compose up -d test-gen
```

- **S4 「MODE=error」는 test-gen에 없다.** `FAIL_RATE=100`(전부 503)으로 대신할지, 오류 모드를 `[measure]`로 더할지 정해야 한다 (`docs/measure-conditions-diff.md` 「ef8bac2에 아직 없는 것」).
- S3의 「정상」 구간은 test-gen 지연을 실제 LLM 중앙값으로 둔다 (측정 조건 4절). 그 값은 12/29 실제 LLM 30회 전에는 없으니, 12/20 시범 때 쓸 임시값을 정해야 한다.

### 진짜 llm-server(11·13번)로 바꾸기

```powershell
$env:COMPOSE_FILE = "docker-compose.yml:chips/tetris/compose.yml:../llm-msa-breakeven/msa/measure.override.yml"   # test-gen 뺌
$env:ENGINE_SERVERS = "http://<11번 주소>:8081,http://<13번 주소>:8081"
docker compose up -d comment-engine
```

- 바꾸기 전에 11·13번을 **운영 요청 차단** 상태로 둔다 (측정 조건 5절, 윤세연 담당). 운영 모놀리식과 GPU를 다투면 값이 흔들린다.
- `e2e/test-gen/compose.yml` 주석의 「11·13번 llm-server 잠금 수정 전에는 바꾸지 않는다」는 풀렸다. 잠금 수정은 11/30 Finesse main(`7f817cf`)에 들어갔고, 12/9 두 서버 모두 그 버전으로 도는 것을 확인했다 (윤세연, 12/23 회신).
- 실제 LLM 30회 전에 llm-server seed 칸(Finesse `measure/llm-seed` 브랜치)이 main에 병합돼 11·13번에 반영돼 있어야 한다. 반영한 커밋을 측정 일지에 적는다.

---

## 3. S6 주입 (코멘트 경로 메모리 고갈)

주입 코드는 `paper-msa` = `paper-mono` = `4cbf487`에 있다 (정한비 #41, 엔진 `MemoryLeakFault`, `@Profile("fault")`). MSA comment-engine과 독립 앱 두 앱의 파일이 같다.

| 항목 | 값 |
|---|---|
| 켬 (= t0) | `POST /fault/memory-leak` — 다시 불러도 t0는 그대로 |
| 상태 | `GET /fault/memory-leak` → `running`, `started_at`, `held_mb`, `mb_per_tick`, `tick_ms` |
| 끔 | `DELETE /fault/memory-leak` (붙잡은 메모리를 놓음) |
| 포트 (컨테이너 안) | comment-engine 7001 / tetris-app 8092 / chess-app 8093 |
| 새는 속도 | `tick_ms`마다 `mb_per_tick` MB (소수 가능, 0.01~64). 측정 덮어쓰기 파일에서 `FAULT_LEAK_MB_PER_TICK=${S6_LEAK_MB_PER_TICK:-0.2}`, `FAULT_LEAK_TICK_MS=50` |
| 프로필 | 측정 덮어쓰기 파일이 엔진이 든 서비스에 `SPRING_PROFILES_ACTIVE=docker,fault`를 건다 (MSA comment-engine, 독립 앱 tetris-app·chess-app). 켜 두기만 하면 아무것도 붙잡지 않는다 |

측정 조건 4절의 절차를 명령으로 옮기면 이렇다. MSA는 `<svc>`=`comment-engine`, `<port>`=`7001`. 독립 앱은 재는 분야의 앱 (`tetris-app` 8092 / `chess-app` 8093).

```powershell
# 0. 새는 속도를 정했으면 창에 넣고 띄운다 (안 주면 0.2). MSA·독립 앱 같은 값
$env:S6_LEAK_MB_PER_TICK = "0.2"
docker compose up -d
python bench/preflight.py --version msa --pc pc24 --workdir ../commentengine   # 「S6 새는 속도」 줄 확인
# 1. 다른 창에서 종료 시각을 받아 둔다
docker events --filter "container=<코멘트 모듈 컨테이너 이름>" --filter "event=die" --format "{{.Time}} {{.Action}}"
# 2. 두 분야 도메인 API에 일정 부하 (bench/h2_fault.py가 한다) → 기준값 60초
# 3. 스위치 켬 = t0 (응답의 started_at)
docker compose exec <svc> bash -c "exec 3<>/dev/tcp/localhost/<port> && printf 'POST /fault/memory-leak HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\nConnection: close\r\n\r\n' >&3 && cat <&3"
#    상태 보기: 위 명령에서 POST → GET
# 4. 프로세스가 죽으면 docker events에 die → t_down. 그 뒤 60초 관찰
# 5. 수동 재시작 (4절) → 첫 정상 응답까지가 복구 시간. 재시작하면 스위치는 꺼진 채로 뜬다
```

- `-XX:+ExitOnOutOfMemoryError`가 있어야 OOM에서 프로세스가 바로 끝난다 (`measure.override.yml`에 있음). 없으면 JVM이 OOM 뒤에도 살아서 t_down이 안 생긴다.
- 컨테이너 메모리(1g)보다 힙(512m)이 작아서, 먼저 오는 것은 힙 OOM이다. `docker events`에서 `oom`이 아니라 `die`로 잡힌다.
- 새는 속도는 시범에서 정한다: `t0 → t_down`이 60~180초에 드는 가장 작은 값 (tick 50ms 고정). 0.2MB/50ms = 초당 4MB라 빈 힙 512MB면 약 130초. 정한 값은 측정 일지에 적고 두 구조에 같은 값을 준다.
- 독립 앱은 엔진이 앱 안에 있어서, 스위치를 켜면 그 앱(분야 API까지)이 같이 죽는다. 이것이 S6에서 보려는 구조 차이다.
- 컨테이너 안에 curl이 없어 bash `/dev/tcp`로 부른다 (compose 헬스체크와 같은 방식). 주입 API를 밖에 열 필요가 없다.

---

## 4. 수동 재시작

compose에 `restart`가 없어서 죽은 컨테이너는 그대로 멈춰 있다. 측정 조건도 「자동 재시작 안 함」이다.

```powershell
docker compose ps -a                          # Exited 인 서비스 확인
docker compose start comment-engine           # 같은 컨테이너를 다시 켬 (설정 그대로)
# 설정(환경 변수)을 바꿨으면 start가 아니라 up -d (컨테이너를 새로 만듦)
docker compose up -d comment-engine
docker compose ps comment-engine              # healthy가 될 때까지
```

- 복구 시간은 「재시작 명령」부터가 아니라 「장애 해제 후 첫 정상 응답」까지다 (측정 조건 4절). `bench/h2_fault.py`가 첫 2xx 시각을 기록한다.
- 설정 파일(`config-repo/`, `chips/tetris/config/`)만 바꿨다면 `restart`로 충분하다 (다시 빌드 없음). Java 코드를 바꿨으면 `gradlew build` → `up -d --build`.
- **12번(시연) PC는 다르다.** 시연용은 꺼지면 안 되니 `docker update --restart unless-stopped`를 건다. 측정 PC에는 걸지 않는다.

---

## 5. 재태그 (`paper-*-r2`)

측정 대상 코드나 설정을 고쳐야 하면 (측정 조건 10절):

1. 고치기 전에 위성훈에게 알린다 (12/21 이후에는 위성훈이 직접 한다).
2. 고친 커밋에 새 태그를 찍는다. 이미 있는 태그는 옮기지 않는다.
3. 태그 기록표와 측정 조건 문서 끝 「변경 기록」에 일시, 내용, 사유, 영향 항목을 적는다.
4. **영향받는 항목만** 다시 잰다.

```bash
cd commentengine
git fetch --tags
git checkout main && git pull
git log --oneline paper-msa..HEAD          # 태그 뒤에 무엇이 들어왔는지 확인
git tag -a paper-msa-r2 -m "측정 대상 MSA 재고정: <사유 한 줄>"
git push origin paper-msa-r2
git show paper-msa-r2 --stat               # 찍힌 커밋 확인
```

- 독립 앱은 `paper-mono-r2`. 두 번째 고침은 `-r3`.
- 잘못 찍었으면 **밀어 넣기 전에만** `git tag -d paper-msa-r2`로 지운다. 이미 push했다면 지우지 말고 다음 번호로 다시 찍고 기록표에 사유를 적는다 (다른 사람이 받아 갔을 수 있음).
- 변경 시나리오 브랜치(`exp/h1-cN-msa|mono`)는 태그에서 갈라지고 병합하지 않는다. 태그를 다시 찍으면 그 뒤 시나리오 브랜치는 새 태그에서 만든다.

---

## 6. 결정이 필요한 것 (인수인계 시점)

| # | 내용 | 이유 |
|---|---|---|
| 1 | ~~독립 앱과 태그를 어느 레포에 두는가~~ | 정함 (12/23): 연구계획서대로 commentengine. `[measure]` 커밋도 commentengine에 영역 접두어와 함께 (`[measure][engine]` 등). llm-server seed만 Finesse 레포 |
| 2 | 측정 일정을 언제로 다시 잡는가 | 12/20 시범·12/22 방문 무산. 구현이 시작되지 않아 연구계획서의 12/24 구현 재개안(보고 1/15)에 해당 (12/23) |
| 3 | S4를 `FAIL_RATE=100`으로 대신할지 | test-gen에 오류 모드 없음. 12/23 코드 확인: 엔진 `GenerationClient`는 200·422가 아닌 응답(503·500·502 모두)을 똑같이 「다음 서버로, maxAttempts번」 처리한다. 그래서 `FAIL_RATE=100`(전부 503)과 별도 오류 모드의 엔진 동작은 같다 → **코드 추가 없이 `FAIL_RATE=100` 권장** (위성훈 확인 대기) |
| 4 | ~~S3 동시 부하를 어떻게 걸지~~ | 정함 (12/24): 측정 때만 합치기를 끈다 (`light.cache.coalesce=false`, `docs/measure-conditions-diff.md` 확인 필요 1) |
| 5 | gateway 경로별 응답 제한(heavy 120초 등)을 둘지 | 지금은 전역 60초뿐 |

## 7. `h1-chess-before` 상태 (12/19 확인, 12/23 재확인)

- **12/23 `ef8bac2`에 찍음** (`docs/tag-log.md`). `fix/defense-desc`는 `h1-chess-done`까지 병합하지 않는다.
- 레포 이름이 `CommentEngine`으로 바뀌어 옛 주소는 넘겨 준다. 받아 둔 곳에서는 `git remote set-url origin https://github.com/SM-Finesse/CommentEngine.git`

- commentengine에 태그가 하나도 없다 (`git tag` 빈 결과).
- main은 `ef8bac2`(12/06)에서 움직이지 않았고, Java 체스 칩 커밋은 아직 없다. Python 체스 칩(11/30~12/3)은 이미 main에 있다.
- 따라서 `h1-chess-before`는 지금 찍어도 `ef8bac2`에 찍힌다. 이 레포 README의 고정 커밋과 같다.
- 주의: 병합되지 않은 브랜치 `fix/defense-desc`(12/07, 테트리스 칩 각주 설명)가 있다. 태그 뒤에 병합되면 RQ1 범위에 칩 변경으로 섞인다 (엔진 영역 밖이라 엔진 줄 수에는 안 들어감). 병합할지 버릴지 태그 전에 정한다.

```bash
git checkout ef8bac2
git tag -a h1-chess-before -m "RQ1 기준점: Java 체스 칩 작업 시작 전 (ef8bac2)"
git push origin h1-chess-before
```
