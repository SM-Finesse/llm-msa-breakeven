# MSA 논문 — 사실 확인 회신 (윤세연, W1~W5)

**작성** 2026-12-08 · 윤세연
**기준 코드** (회신 시점 최신)
- 엔진 · 칩: `SM-Finesse/CommentEngine` main `ef8bac2` (2026-12-06)
- llm-server: `SM-Finesse/Finesse` main `7f817cf` (2026-12-01)

경로는 레포 루트 기준이며, `CE/` = CommentEngine 레포, `FN/` = Finesse 레포입니다. 줄 번호는 위 커밋 기준입니다.

서버 상태는 2026-12-09에 11·13번에서 직접 확인했습니다. "제안"으로 표시한 부분은 지금 코드에 없는 것입니다.

**12/28 후속** — 아래 회신 본문은 12/8 기준 기록이라 그대로 두고, 그 뒤 바뀐 것만 여기에 적습니다.

| # | 12/8 회신 | 12/28 지금 |
|---|---|---|
| W1 | 11·13번 `7f817cf` | 11·13번 `a18dd57`(Finesse #48)로 반영 (12/28). 측정 기간 운영 요청 차단은 12/29 측정 전에 정함 |
| W2 | 생성 seed는 llm-server가 요청마다 무작위. 엔진이 몸통에 seed를 넣으면 422 | `/v1/generate`에 선택 칸 `seed` 추가 (Finesse #48, `a18dd57`). 주지 않으면 지금처럼 요청마다 무작위. 엔진은 `engine.measure.seed`(`ENGINE_MEASURE_SEED`)를 켰을 때만 seed를 보냄 (기본 꺼짐) |
| W5 제안 1 | 엔진 프롬프트 로그 옵션 (제안) | 구현됨: `engine.measure.log-prompts`(`ENGINE_LOG_PROMPTS`) — 로거 `measure.prompt`에 `kind · write · seed · sha256 · body`. sha256은 **seed를 뺀 몸통**으로 계산해 두 구조의 프롬프트를 해시로 견줌 (CommentEngine #40) |
| W5 제안 2 | 칩 비교 표현 · llm-server seed 고정 (제안) | 구현됨: 칩 `measure.seed`(`MEASURE_SEED`) — light (씨앗, username, updated_at), heavy (+ 챕터)로 요청마다 새 난수 (CommentEngine #40). 독립 앱 복사본에도 같은 변경 (#43). 체스 칩(Java)은 무작위 부분이 없어 해당 없음 |
| 측정 기준 | MSA `ef8bac2` | 측정 태그 `paper-msa` · `paper-mono` = CommentEngine `4cbf487` (#40 · #43 포함) |

12/28 11·13번 확인: heavy 8/8, light 4/4, 같은 seed 두 번 → 같은 문장, 11번과 13번이 같은 seed에 같은 문장, seed 없음 → 요청마다 다름.

---

## 요약

| # | 답 (한 줄) |
|---|---|
| W1 | **안에서 순서대로 처리합니다.** llm-server는 서버당 생성 잠금 1개. 두 번째 요청은 최대 1초 기다리고, 차례가 안 오면 생성하지 않고 503(+Retry-After: 2) |
| W2 | **temperature · top_p · max_tokens는 엔진**(프롬프트 틀 yml), **모델 파일 · repeat_penalty · n_ctx · seed는 llm-server**. 엔진의 모델 이름은 응답에 적는 표시용일 뿐 |
| W3 | **엔진 · llm-server에는 응답 캐시가 없습니다.** 캐시는 칩(finesse-api)에 있고 light · heavy 각각 10분, 키 `username@updated_at`. 통계 캐시(tetris-analytics)도 따로 10분 |
| W4 | **대체 문장은 칩이 만듭니다.** 엔진은 검사 탈락을 200(실패 표시)으로, 생성 장애를 502 · 503 · 504로 돌려줍니다. llm-server(`/v1/generate`)는 검사 · 대체 문장이 없습니다 |
| W5 | **지금은 최종 프롬프트 전문을 뽑는 로그나 디버그 지점이 없습니다** (422일 때만 로그). 또 칩이 비교 표현을 무작위로 골라서, 같은 입력이어도 프롬프트가 바이트 단위로 같지 않을 수 있습니다. → **제안**: 엔진에 프롬프트 로그 옵션 추가 + 측정 시 무작위 요소(칩 비교 표현, llm-server seed) 고정 |

---

## W1. llm-server가 동시에 2건을 받으면

**답: 안에서 순서대로 처리합니다. 2건이 함께 생성되지 않습니다.**

- llm-server 생성기는 잠금 하나로 한 번에 1건만 생성합니다.
  - `FN/llm-server/app/generator.py:202-203` — `self._lock = threading.Lock()` ("서버당 동시 1건")
  - `FN/llm-server/app/generator.py:249` — 생성 전에 `self._lock.acquire(timeout=...)`
- 프로세스도 하나입니다. 실행 명령에 워커 수 옵션이 없어 uvicorn 기본(1개)으로 뜹니다.
  - `FN/llm-server/scripts/start-server.ps1:71` — `python -m uvicorn app.main:app --host 0.0.0.0 --port $Port`
- 엔진이 쓰는 `/v1/generate`는 잠금을 **최대 1초**만 기다립니다. 그 안에 차례가 오지 않으면 생성하지 않고 **503 + `Retry-After: 2`** 를 돌려줍니다.
  - `FN/llm-server/app/main.py:404-406` — `LLM_GENERIC_LOCK_TIMEOUT` (기본 1초)
  - `FN/llm-server/app/main.py:419-422` — 503 응답
  - `FN/llm-server/app/main.py:42-46` — 도입 이유(11/30): 무한 대기하면 엔진이 떠난 요청이 GPU를 잡음
- 엔진 쪽에서도 서버 한 대에 한 번에 1건만 보냅니다. 서버마다 줄(`ServerGate`)이 있고, light가 section보다 먼저입니다.
  - `CE/config-repo/comment-engine.yml:12` — `engine.gate.permits: 1`
  - `CE/microservices/comment-engine/src/main/java/com/commentengine/engine/ServerGate.java:10-21`
- 엔진은 503을 받으면 그 서버를 빼지 않고 **다음 서버로** 보냅니다(장애 재시도 최대 3번).
  - `CE/.../engine/GenerationClient.java:121` (503은 빼 두지 않음), `CE/config-repo/comment-engine.yml:11` — `max-attempts: 3`

**측정에 영향을 주는 점**
- 엔진 하나만 쓰면 엔진의 줄(permits 1) 때문에 같은 서버에 2건이 겹치지 않습니다. **겹치는 경우는 llm-server를 다른 곳과 함께 쓸 때**입니다. 예: 엔진이 두 개(독립 앱 구조에서 앱마다 엔진), 또는 운영 모놀리식 백엔드가 같은 서버의 light · heavy 경로를 쓰는 경우. 기존 경로(light · heavy)와 `/v1/generate`는 **같은 잠금**을 씁니다(`main.py:46`).
- 이때 늦게 온 쪽은 1초 뒤 503을 받고 다른 서버로 넘어가므로, 겹침은 "대기"가 아니라 **"다른 서버로 우회 + 최대 1초 지연"** 으로 나타납니다.

**지금 서버 확인 (2026-12-09)**
- 11·13번 모두 `7f817cf` (main, 2026-12-01)로 돌고 있습니다. `/v1/generate`와 잠금 대기 상한(`LLM_GENERIC_LOCK_TIMEOUT`, 기본 1초)이 들어간 코드입니다.
- 두 서버에 `/v1/generate`를 직접 보내 200 응답을 받았습니다 (11번 452ms, 13번 437ms, `max_tokens` 8).
- 11·13번은 11/11부터 운영 모놀리식 서비스용으로도 켜져 있습니다. 측정 중에 운영 요청(light · heavy 경로)이 들어오면 위의 "겹침"이 생기므로, 측정 기간에 운영 요청을 막을지 정해야 합니다.

---

## W2. 모델 · temperature · 최대 토큰 설정 위치 (정한비 J4와 같은 답)

| 설정 | 정하는 곳 | 근거 |
|---|---|---|
| temperature · top_p · max_tokens | **엔진** — 프롬프트 틀 yml의 `decoding` 칸 | `CE/config-repo/prompts/sentence.yml:9-12` (0.4 / 0.9 / 119), `summary.yml:9-12` (0.4 / 0.9 / 160), `section.yml:14-17` (0.4 / 0.9 / 160) |
| (위 값의 전달) | 엔진이 `/v1/generate` 몸통에 그대로 넣음 | `CE/.../engine/GenerationClient.java:153-161` |
| (llm-server의 처리) | 받은 값을 그대로 씀. max_tokens는 필수, 나머지는 빠졌을 때만 기본값 | `FN/llm-server/app/main.py:413`, `FN/llm-server/app/schemas.py:173-178` |
| 모델 파일 | **llm-server** — 환경 변수 `LLM_MODEL_PATH` (실행 시 `-ModelPath`) | `FN/llm-server/app/generator.py:5`, `start-server.ps1:64` |
| repeat_penalty | **llm-server** — 환경 변수 `LLM_REPEAT_PENALTY` (실행 스크립트 기본 1.1) | `generator.py:7, 238-239`, `start-server.ps1:20, 66` |
| n_ctx | **llm-server** 코드 (2048) | `generator.py:192-193, 201` |
| 생성 seed | **llm-server** — 요청마다 무작위 | `generator.py:234-237` |
| 응답의 모델 이름 | 엔진 환경 변수 `ENGINE_MODEL_NAME` — **표시용**. 실제 모델을 고르지 않음 | `CE/config-repo/comment-engine.yml:14` ("생성 서버가 모델 이름을 안 줌") |

**변경 시나리오 C2에 주는 의미**
- temperature · top_p · max_tokens를 바꾸면 **엔진 설정(yml)만** 바뀝니다. 엔진은 다시 빌드하지 않고 재시작만 하면 됩니다(`CE/config-repo/prompts/README.md:3`).
- 모델을 바꾸면 **llm-server 재시작**이 필요하고, 엔진의 `ENGINE_MODEL_NAME`도 함께 바꿔야 응답 표시가 맞습니다.
- `/v1/generate` 몸통에 다른 칸(seed, repeat_penalty 등)을 넣으면 422입니다(`CE/e2e/test-gen-check.sh:63`). 그래서 지금 구조로는 엔진이 seed · repeat_penalty를 정할 수 없습니다.

---

## W3. 캐시

**답: 엔진과 llm-server에는 코멘트 응답 캐시가 없습니다. 캐시는 칩(finesse-api)에 있습니다.**

| 위치 | 대상 | 유지 시간 | 키 | 근거 |
|---|---|---|---|---|
| finesse-api (tetris 칩) | light 코멘트 응답 | 10분 (쓴 뒤부터), 최대 1,000개 | `username@updated_at` | `CE/chips/tetris/config/finesse-api.yml:19-21`, `CE/chips/tetris/finesse-api/src/main/java/com/finesse/composite/LightCommentService.java:85-86, 100` |
| finesse-api (tetris 칩) | heavy 챕터 결과 | 10분, 최대 1,000개 | `username@updated_at` (light와 같음) | `finesse-api.yml:28-30`, `.../heavy/HeavyStream.java:83-86` |
| tetris-analytics | 통계 응답 | 10분 (쓴 뒤부터) | 정규화한 username | `CE/chips/tetris/tetris-analytics/src/main/resources/application.yml:40`, `.../config/CacheConfig.java:22-25`, `.../service/StatsService.java:115` |

캐시에 **넣지 않는** 경우
- light: 대체 문장이 하나라도 섞였거나 하이라이트가 3개가 아닐 때 (`LightCommentService.java:113-115, 174-177`)
- heavy: ok 챕터만 넣음. 보낼 항목이 없어 `NO_DATA`인 챕터는 넣지 않음 (`HeavyStream.java:166-170`)
- 엔진 에러(502 · 503 · 504)는 캐시에 남지 않음 (`LightCommentService.java:109`)

엔진과 llm-server에서 확인한 것
- 엔진(`CE/microservices/comment-engine`)에는 캐시 코드가 없습니다(검색 결과 없음).
- llm-server의 `lru_cache`는 **설정 파일 읽기용**이고 응답 캐시가 아닙니다 (`FN/llm-server/app/light_rules.py:77`, `light6.py:87`).

**LLM을 거치지 않는 경로의 지연을 잴 때**: 같은 유저를 10분 안에 다시 요청하면 칩 캐시에서 바로 나옵니다. 통계가 다시 계산돼 `updated_at`이 바뀌면 키가 달라져 다시 생성합니다.

---

## W4. 검사 탈락 시 대체 문장과 장애 시 응답

**답: 엔진은 대체 문장을 만들지 않습니다. 대체 문장은 칩이 만듭니다.**

### 엔진 (comment-engine)

| 상황 | 엔진 동작 | 응답 | 근거 |
|---|---|---|---|
| 검사 탈락 | 같은 메시지로 다시 생성, 최대 3번(처음 1 + 다시 2). 끝내 탈락하면 실패 표시 | **200** — light는 `failed[]`에 key, 요약 탈락이면 `summary` null / section은 `status: failed`, 본문 `""` | `CE/.../engine/SentenceWriter.java:20-23, 63-79`, `CommentService.java:39, 86-96, 112-117` |
| 생성 서버 응답 시간 초과 · 마감 | 요청 전체를 실패로 (부분 결과 버림) | **504** `LLM_TIMEOUT` | `GenerationClient.java:145-146`, `EngineFailure.java:21-23` |
| 생성 서버 모두 닿지 않음 · 계속 실패 | 요청 전체를 실패로 | **503** `LLM_UNAVAILABLE` + `Retry-After` | `GenerationClient.java:70-75, 148-149`, `EngineErrorHandler.java:59-67` |
| 생성 서버가 422 | 다시 보내지 않음 | **502** `LLM_FORMAT` | `GenerationClient.java:117-119` |
| 그 밖 내부 오류(틀 조립 실패 등) | | **500** `LLM_FORMAT` | `EngineErrorHandler.java:69-80` |

상태 코드는 `CE/util/src/main/java/com/commentengine/util/ErrorCode.java:4-7` (400 / 502 / 503 / 504). light는 항목 문장과 요약을 동시에 만들고, 하나라도 생성 장애가 나면 나머지를 멈추고 그 에러로 끝냅니다(`CommentService.java:132-135`).

### 칩 (finesse-api)

| 상황 | 칩 동작 | 화면 응답 | 근거 |
|---|---|---|---|
| light: 엔진이 못 만든 항목 · 요약 | **칩의 대체 문장 틀**로 채움 (캐시하지 않음) | **200** | `LightCommentService.java:42, 160-177` |
| heavy: section `failed` | 챕터를 `FAILED`로, 본문 없음 (**대체 문장 없음**) | 스트림 이벤트 `failed` | `.../heavy/HeavyStream.java:232-236` |
| heavy: 전체 마감까지 안 온 챕터 | `TIMEOUT` | 스트림 이벤트 `timeout` | `HeavyStream.java:36, 235` |
| heavy: rivals · 항목 없는 챕터 | 엔진을 부르지 않고 칩 문장 (`RivalsFootnote`, `NO_DATA`) | ok | `HeavyStream.java:162-170` |
| 엔진 에러 | 화면 코드로 변환 | 503 `LLM_UNAVAILABLE`(+Retry-After) / 502 `LLM_FORMAT` / 504 `LLM_TIMEOUT` | `.../ApiErrorHandler.java:40-53` |

### llm-server (`/v1/generate`)

- 검사 · 다시 생성 · 대체 문장이 **없습니다**. 받은 messages로 한 번 생성해 돌려줍니다 (`FN/llm-server/app/main.py:41`).
- 응답 코드: 200 / 413 입력 길이 초과 / 503 생성기 사용 중(+`Retry-After: 2`) / 502 그 밖의 실패 (`main.py:409-428`).
- 참고: 모놀리식 경로(`/v1/light/*`, `/v1/comment/heavy-chapter`)는 llm-server **안에서** 검사하고 대체 문장을 200으로 보냅니다(`fallback: true`, `main.py:32-37`). **MSA 경로와 모놀리식 경로는 대체 문장을 만드는 위치가 다릅니다.** 두 구조의 코멘트 경로를 맞출 때 이 차이를 고려해야 합니다.

---

## W5. 최종 프롬프트 문자열을 뽑을 수 있는가

**답: 지금 코드에는 정상 흐름에서 최종 프롬프트 전문을 남기는 로그나 디버그 지점이 없습니다.**

| 위치 | 남기는 것 | 근거 |
|---|---|---|
| 엔진 | 생성 서버가 **422로 거절했을 때만** 보낸 몸통 전문을 error 로그로 | `CE/.../engine/GenerationClient.java:118` |
| 엔진 | 검사 탈락 시 **생성 결과**(프롬프트 아님)를 info 로그로 | `SentenceWriter.java:77` |
| 엔진 | 응답에는 틀 버전만 (`versions.prompt`, 예: `sentence-v1+summary-v2`) | `CommentService.java:98, 194-200` |
| llm-server | 토큰 수 · 시간 · seed만. messages는 남기지 않음 | `FN/llm-server/app/generator.py:273-275` |
| 시험용 생성 서버 (test-gen) | 응답 코드 · 시간만. 몸통은 남기지 않음 | `CE/e2e/test-gen/TestGenServer.java:80-99` |

프롬프트는 엔진이 틀(yml) + 칩 요청으로 조립합니다(`CE/.../engine/prompt/PromptBuilder.java`). 엔진의 조립 자체에는 무작위 요소가 없습니다.

**바이트 단위 비교 전에 알아야 할 점: 칩이 프롬프트에 무작위를 넣습니다.**
- light: 비교 표현을 요청마다 무작위로 고름 — `CE/chips/tetris/finesse-api/.../light/LightRequestBuilder.java:84`, 난수는 `ThreadLocalRandom` (`LightCommentService.java:133`)
- heavy: 비교 표현을 무작위로 고름 — `.../heavy/HeavyChapters.java:98`, 난수는 `new Random()` (`HeavyConfiguration.java:29`)
- 그래서 **같은 입력이어도 엔진에 들어가는 요청이 매번 같지 않을 수 있고**, 최종 프롬프트도 달라질 수 있습니다. 생성 결과는 llm-server가 요청마다 seed를 무작위로 바꾸므로(`generator.py:234-237`) 더더욱 같지 않습니다.

### 제안 (지금 코드에는 없음 — 12/14 확정 때 함께 결정)

**1. 엔진에 프롬프트 로그 옵션 추가**
- 환경 변수(이름 예: `ENGINE_LOG_PROMPTS`)를 켰을 때만, 엔진이 생성 서버로 보내기 **직전의 몸통 전문**(messages + 디코딩 값)과 그 SHA256을 로그에 남깁니다. 끄면 지금과 같습니다.
- 넣을 위치: 몸통을 만드는 곳 `CE/.../engine/GenerationClient.java:153-161` 바로 뒤. 독립 앱 구조에도 같은 옵션을 넣어야 두 구조를 같은 방식으로 비교할 수 있습니다.
- 측정 중에는 끄거나, 켠 상태와 끈 상태의 지연 차이를 따로 재야 합니다(로그 쓰기 비용).
- 엔진 코드 변경이라 엔진 담당(박덕현 · 정한비)과 합의가 필요합니다.

**2. 측정할 때 무작위 요소 고정**

| 무작위 요소 | 지금 | 고정하려면 |
|---|---|---|
| light 비교 표현 (칩) | `ThreadLocalRandom` (`LightCommentService.java:133`) | 시드를 받는 난수로 바꾸고, 시드를 환경 변수나 요청 값으로 받기 |
| heavy 비교 표현 (칩) | `new Random()` (`HeavyConfiguration.java:29`) | 같음 |
| 생성 seed (llm-server) | 요청마다 무작위 (`generator.py:234-237`) | `/v1/generate`에 seed 칸 추가. 지금은 모르는 칸이면 422(`schemas.py:173-178`)라서 llm-server · 엔진 몸통(`GenerationClient.java:153-161`)을 함께 바꿔야 함 |

- 세 가지를 고정하면 같은 입력에서 **프롬프트가 바이트 단위로 같고**, 생성 결과도 같은 서버 · 같은 모델에서 다시 나옵니다. (참고: 11월 논문용 실험(P0 · P1 · FT)에서 llm-server에 seed를 고정해 같은 요청이 두 서버에서 같은 출력을 내는 것을 확인했습니다.)
- 고정하지 않으면 바이트 비교는 "같은 비교 표현이 뽑힌 경우"에만 성립하고, 지연 측정에는 출력 길이 차이가 섞입니다.
- llm-server 쪽 seed 칸 추가는 윤세연이 맡을 수 있습니다.

---

## 비밀 값

회신에 실제 주소 · 토큰은 넣지 않았습니다. 관련 환경 변수 이름: `ENGINE_SERVERS`, `ENGINE_MODEL_NAME`, `PROMPTS_DIR`, `CONFIG_DIR` (엔진) / `LLM_MODEL_PATH`, `LLM_REPEAT_PENALTY`, `LLM_GENERIC_LOCK_TIMEOUT`, `LLM_JSON_MODE`, `GGML_VK_VISIBLE_DEVICES` (llm-server).
