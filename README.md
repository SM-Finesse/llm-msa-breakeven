# llm-msa-breakeven

> When does microservices pay off? A controlled comparison of an LLM commentary engine shared across domains vs. standalone apps.

CommentEngine(MSA)과 같은 기능을 하나로 묶은 독립 앱을 **같은 PC, 같은 조건**에서 재서,
**어느 조건에서 MSA가 유리하고 어느 조건에서 불리한지** 비교하는 연구의 공통 레포다.
결론이 "MSA가 손해"로 나와도 그대로 적는다.

- 비교 대상 MSA: [`SM-Finesse/commentengine`](https://github.com/SM-Finesse/commentengine). 기준점은 main `ef8bac2` (2026-12-06, PR #37, `h1-chess-before`)
- 측정 대상은 Java 체스 칩과 `[measure]` 커밋(프롬프트 로그·난수 시드·S6 주입)이 들어간 뒤 찍는 `paper-msa` · `paper-mono` 태그다. 독립 앱도 commentengine의 `standalone/`에 둔다 (연구계획서 4절)
- 힙·메모리·캐시 같은 측정 설정은 코드를 고치지 않고 이 레포의 `msa/measure.override.yml`로 덮어쓴다
- PI: 위성훈

## 폴더

| 폴더 | 담는 것 |
|---|---|
| `docs/` | 설정 대조표, 측정 일지, 태그 기록표, 기동·기능 테스트 기록, 사실 확인 요청·답변 |
| `msa/` | 비교 대상 MSA를 고정 커밋으로 받는 방법 |
| `standalone/` | 독립 앱 코드 (MSA 코드에서 파생) |
| `bench/` | 부하 생성·지연 주입·결과 수집 스크립트 |
| `results/` | 측정 결과와 그때의 환경 기록 |

## 일정

| 날짜 | 일 |
|---|---|
| 12/24~ | 구현 재개 (연구계획서의 12/14 미완 시 재개안). 세부 날짜는 위성훈 확인 대기 |
| 미정 (원안 12/25~29) | 측정. 위성훈 확인 대기 |
| 1/15 (원안 1/4) | 교수님 보고. 재개안 기준, 위성훈 확인 대기 |
| 화요일 (12/29, 1/5, 1/12, 1/19, 1/26) | 학교 측정 PC 사용일 (교수님 허락, 1월까지). 12/15·12/22는 PC 오프라인·출입 불가로 못 씀 |

구현과 시험은 어디서나 한다. **측정은 학교 측정 PC에서만** 한다 (두 구조의 조건을 같게 하기 위해).

## 커밋·태그 규칙 (commentengine, 연구계획서 4절 요약)

- 한 커밋에는 한 영역만: `[engine]` `[contract]` `[chip-tetris]` `[chip-chess]` `[app-tetris]` `[app-chess]` `[infra]`
- 측정용 수정(프롬프트 로그·난수 시드·S6 주입)은 `[measure]` + 영역 접두어. llm-server seed만 Finesse 레포
- 태그 순서: `h1-chess-before`(ef8bac2) → 체스 칩·`[measure]` → `h1-chess-done` → `paper-msa`·`paper-mono`
- 엔진 `[measure]` 커밋은 독립 앱에 엔진을 복사하기 **전에**. 복사본은 복사한 뒤 고치지 않는다
- 변경 시나리오 브랜치 `exp/h1-cN-msa|mono`는 `paper-*` 태그에서 갈라지고 **병합하지 않는다**
- push한 태그는 지우지 않는다. 다시 찍을 땐 `paper-*-r2`로, 사유는 `docs/tag-log.md`에

## 공개 레포 보안 규칙 (반드시)

이 레포는 **공개**다. 아래는 커밋하지 않는다.

- 토큰, 비밀번호, API 키
- 실제 서버 주소 (학교 내부 IP, 개인 도메인의 내부 경로 등)
- `.env` 파일 (값은 `.env.example`에 **변수 이름만** 적는다)
- 다른 사람의 닉네임·개인정보가 들어간 원본 응답

CI가 흔한 실수(내부 IP, `password=`, `token=` 등)를 검사해서 걸리면 실패한다.
걸렸다면 커밋을 고치기 전에 그 값이 진짜 비밀이었는지 먼저 확인하고, 진짜였다면 그 비밀을 바꾼다.

## 담당

| 사람 | 맡은 것 |
|---|---|
| 위성훈 | PI, 측정 항목·조건 결정, 교수님 보고 |
| 박덕현 | MSA 쪽 사실 확인(P1~P8), 측정 PC·환경, 레포·CI, 설정 대조표, 태그 기록표, 인프라 인수인계 |
| 정한비 | 칩 → 엔진 호출, 독립 앱 구성 (J1~J4), 독립 앱 파생 방식 기록, 시나리오 기록(C3·C4·C6·C7) |
| 윤세연 | llm-server 동작 (W1~W5), 프롬프트 동일성 확인, C1~C8 근거표 |
| 호준수 | 화면 동일성 확인, 시나리오 기록(C1·C2·C8) |
| 조성빈 | 시나리오 결과표, 측정 기록 교차 확인 |

담당이 바뀌면 이 표를 고친다.
