# 측정 일지

측정한 날마다 한 줄. 결과 파일은 `results/`에 두고 여기에는 경로만 적는다.

| 날짜 | 측정 PC | 구조 | 시나리오 | 결과 파일 | 특이 사항 |
|---|---|---|---|---|---|
| 12/15 (화) | — | — | — | — | 측정 안 함: 학교 PC 오프라인 (12/13~) |
| 12/22 (화) | — | — | — | — | 측정 안 함: 출입이 안 돼 방문 무산. 24번은 12/23 정상화 |
| 12/23 (수) | pc24 | msa | 시범 점검 (잠정, 측정 아님): preflight, coalesce | `2026-12-23_pc24_msa_preflight.md`, `2026-12-23_pc24_msa_coalesce.jsonl` | pc24 · CPU 12 · 메모리 15.5 GiB · MaxHeapSize 512MB 서비스 4/4 · MSA ef8bac2 (h1-chess-before) · 독립 앱 - · 생성 서버 test-gen. 측정용 유저는 점검용 임시 1명 |
| 12/27 (일) | pc24 | msa·mono | 점검만 (측정 아님): 두 구조 preflight, 요청 없이 | — | pc24 · CPU 12 · 메모리 15.5 GiB · MaxHeapSize 512MB 서비스 MSA 5/5·독립 앱 4/4 · 4cbf487 (paper-msa = paper-mono) · 생성 서버 test-gen |
| 12/29 (화) | | | | | |
| 1/5 (화) | | | | | |
| 1/12 (화) | | | | | |
| 1/19 (화) | | | | | |
| 1/26 (화) | | | | | |

## 측정 전에 매번 기록할 환경

- 측정 PC 번호
- `docker info --format "{{.NCPU}}"`, 전체 메모리
- 각 서비스 `MaxHeapSize` (`docker compose exec <서비스> java -XX:+PrintFlagsFinal -version`)
- 비교 대상 MSA 커밋, 독립 앱 커밋
- 쓴 llm-server (진짜 / 가짜 생성 서버)

`bench/preflight.py`가 위 다섯 가지를 한 번에 모으고, 측정 조건(힙 512MB·메모리 1g·재시작 없음·추적 0·캐시)이 실제 컨테이너에 걸렸는지도 본다.
보고서 맨 끝의 「매번 기록할 환경」 줄을 그날 「특이 사항」 칸에 붙이고, 보고서 파일 경로를 「결과 파일」 칸에 적는다. 하나라도 실패면 측정하지 않는다.
