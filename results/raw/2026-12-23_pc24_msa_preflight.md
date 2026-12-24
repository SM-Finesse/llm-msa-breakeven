# 측정 전 점검 — 2026-12-23 20:38 (pc24, msa)

| 항목 | 결과 | 값 |
|---|---|---|
| docker | 통과 | CPU 12, 메모리 15.5 GiB |
| 서비스 상태 | 통과 | 8개 running/healthy: comment-engine, finesse-api, frontend, gateway, select-screen, test-gen, tetris-analytics, zipkin |
| gateway 조건 | 통과 | 메모리 1g, 재시작 no, 추적 0 |
| gateway 힙 | 통과 | MaxHeapSize 512 MB |
| comment-engine 조건 | 통과 | 메모리 1g, 재시작 no, 추적 0 |
| comment-engine 힙 | 통과 | MaxHeapSize 512 MB |
| finesse-api 조건 | 통과 | 메모리 1g, 재시작 no, 추적 0, 캐시 |
| finesse-api 힙 | 통과 | MaxHeapSize 512 MB |
| tetris-analytics 조건 | 통과 | 메모리 1g, 재시작 no, 추적 0, 캐시 |
| tetris-analytics 힙 | 통과 | MaxHeapSize 512 MB |
| 생성 서버 | 기록 | test-gen (가짜 생성 서버) |
| MSA 커밋 | 기록 | ef8bac2 (h1-chess-before) |
| 독립 앱 커밋 | 기록 | - |
| llm-msa-breakeven 커밋 | 기록 | 3472671 |
| 요청 /api/v1/stats/T1 | 통과 | 200, 6918 ms |
| 요청 /api/v1/comment/T1?scope=light | 통과 | 200, 421 ms |

**판정: 통과**

측정 일지(docs/measurement-log.md) 「매번 기록할 환경」:

    pc24 · CPU 12 · 메모리 15.5 GiB · MaxHeapSize 512MB 서비스 4/4 · MSA ef8bac2 (h1-chess-before) · 독립 앱 - · 생성 서버 test-gen

기동·기능 테스트 기록(docs/test-log.md) 한 줄:

    | 12/23 20:38 | msa | ef8bac2 (h1-chess-before) | - | 통과 | 통과 | 2026-12-23_pc24_msa_preflight.md | |
