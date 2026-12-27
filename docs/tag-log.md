# 태그 기록표

측정 대상 코드에 찍은 태그를 모두 적는다. 찍은 사람이 바로 적는다.
규칙은 작업 규칙 공지와 `docs/handover-infra.md` 5절을 따른다.

- 이미 push한 태그는 옮기지도 지우지도 않는다. 고쳐야 하면 다음 번호(`-r2`, `-r3`)로 새로 찍고 이 표에 사유를 적는다.
- 재태그하면 측정 조건 문서 끝 「변경 기록」에도 같은 내용(일시, 내용, 사유, 영향 항목)을 적고, **영향받는 항목만** 다시 잰다.
- 변경 시나리오 브랜치(`exp/h1-cN-msa|mono`)는 태그에서 갈라지고 병합하지 않는다. 재태그하면 그 뒤 브랜치는 새 태그에서 만든다.

| 태그 | 레포 | 커밋 | 찍은 날 | 찍은 사람 | 무엇을 고정하나 / 사유 | 영향 항목 (재태그일 때) | 이전 태그 |
|---|---|---|---|---|---|---|---|
| `h1-chess-before` | commentengine | `ef8bac2` | 12/23 | 박덕현 | RQ1 기준점 (Java 체스 칩 시작 전). `fix/defense-desc`는 `h1-chess-done`까지 병합 보류 | — | — |
| `h1-chess-done` | CommentEngine | `4cbf487` | 12/27 | 박덕현 | RQ1 끝점. Java 체스 칩(#41)·독립 앱 2개(#41·#42)·측정 계측(#38·#40·#41 S6·#43 복사본 맞춤) 병합 완료. check-copy 두 앱 통과 | — | — |
| `paper-msa` | CommentEngine | `4cbf487` | 12/27 | 박덕현 | 측정 대상 MSA (본체 + chips/). 시나리오 분기점 | — | — |
| `paper-mono` | CommentEngine | `4cbf487` | 12/27 | 박덕현 | 측정 대상 독립 앱 (standalone/). `paper-msa`와 같은 커밋 — 한 레포에 두 구조가 같이 있음 | — | — |

## 찍을 예정

없음 (12/27). 재태그가 필요하면 위 규칙대로 `-r2`.

## 확인하는 명령

```bash
git -C commentengine fetch --tags
git -C commentengine tag -l "h1-*" "paper-*"
git -C commentengine show <태그> --no-patch --format="%h %ad %s" --date=short
```
