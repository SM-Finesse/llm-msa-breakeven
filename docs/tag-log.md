# 태그 기록표

측정 대상 코드에 찍은 태그를 모두 적는다. 찍은 사람이 바로 적는다.
규칙은 작업 규칙 공지와 `docs/handover-infra.md` 5절을 따른다.

- 이미 push한 태그는 옮기지도 지우지도 않는다. 고쳐야 하면 다음 번호(`-r2`, `-r3`)로 새로 찍고 이 표에 사유를 적는다.
- 재태그하면 측정 조건 문서 끝 「변경 기록」에도 같은 내용(일시, 내용, 사유, 영향 항목)을 적고, **영향받는 항목만** 다시 잰다.
- 변경 시나리오 브랜치(`exp/h1-cN-msa|mono`)는 태그에서 갈라지고 병합하지 않는다. 재태그하면 그 뒤 브랜치는 새 태그에서 만든다.

| 태그 | 레포 | 커밋 | 찍은 날 | 찍은 사람 | 무엇을 고정하나 / 사유 | 영향 항목 (재태그일 때) | 이전 태그 |
|---|---|---|---|---|---|---|---|

## 찍을 예정 (아직 없음)

찍으면 이 표에서 지우고 위 표에 한 줄 적는다.

| 태그 | 레포 | 찍는 때 | 막힌 것 |
|---|---|---|---|
| `h1-chess-before` | commentengine | Java 체스 칩 작업 시작 전 (`ef8bac2`, README 고정 커밋과 같음) | 병합 안 된 `fix/defense-desc`를 태그 전에 넣을지 뺄지 |
| `h1-chess-done` | commentengine | Java 체스 칩 완료 | 구현 |
| `paper-msa` | commentengine | 측정 대상 MSA 고정 | 구현 완료 |
| `paper-mono` | 미정 (`docs/handover-infra.md` 6절 결정 1) | 측정 대상 독립 앱 고정 | 독립 앱 |

## 확인하는 명령

```bash
git -C commentengine fetch --tags
git -C commentengine tag -l "h1-*" "paper-*"
git -C commentengine show <태그> --no-patch --format="%h %ad %s" --date=short
```
