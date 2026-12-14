# 사실 확인 요청·답변

위성훈(PI)이 보낸 사실 확인 요청과 각자의 답변을 여기에 둔다.

- `request.md` — 사실 확인 요청 (P·J·W·S 항목)
- `answer-박덕현.md` — P1~P8 답변
- `answer-정한비.md` — J1~J4 답변
- `answer-윤세연.md` — W1~W5 답변

올리기 전에 공개 레포 보안 규칙(README)을 다시 본다. 실제 서버 주소와 비밀 값은 빼고 환경 변수 이름만 남긴다.

## 정정 기록

| 날짜 | 항목 | 정정 내용 |
|---|---|---|
| 12/14 | P2 | tetris-analytics → TETR.IO 지표 수집도 Resilience4j를 쓴다 (`TetrIoResilience.java`). 유저 정보만 직접 구현 재시도. 자세한 값은 `docs/settings-matrix.md` |
