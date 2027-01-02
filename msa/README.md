# 비교 대상 MSA

`SM-Finesse/CommentEngine`을 **태그** `paper-msa`(독립 앱은 `paper-mono`, 둘 다 `4cbf487`)로 쓴다. 측정 중에 main이 바뀌어도 비교 대상은 바뀌지 않는다.

```bash
git clone https://github.com/SM-Finesse/commentengine.git commentengine
cd commentengine
git checkout paper-msa
```

이 폴더 안에 commentengine 코드를 복사해 넣지 않는다. 고정 커밋으로 받아서 쓴다.

## 실행 전 확인

- 레포의 `.env`에는 체스 칩이 빠져 있고 가짜 생성 서버(test-gen)가 들어 있다. 측정할 때 쓰는 `.env`는 측정 일지에 적는다.
- 비교 대상 커밋을 바꿔야 하면 PI와 정하고, `README.md`와 `docs/settings-matrix.md`를 같이 고친다.

## 측정용으로 띄우기

측정 조건 고정 문서 2절의 값(힙 512m, 메모리 1g, 추적 0, 통계 캐시 6시간, 코멘트 캐시 끔)은 고정 커밋을 고치지 않고 `measure.override.yml`로 덮어쓴다.
commentengine 폴더에서 (두 레포를 나란히 받았다고 가정):

```powershell
$env:COMPOSE_FILE = "docker-compose.yml:chips/tetris/compose.yml:chips/chess/compose.yml:e2e/test-gen/compose.yml:../llm-msa-breakeven/msa/measure.override.yml"
docker compose config --quiet
docker compose up -d --build
```

자세한 절차, 시험 서버 모드 전환, 재시작, 재태그는 `docs/handover-infra.md`.

## 독립 앱 측정용으로 띄우기

같은 값을 독립 앱 서비스 이름에 건 `../mono/measure.override.yml`을 쓴다. MSA를 내린 뒤 띄운다 (같은 경로를 써서 동시에 못 띄움).

```powershell
docker compose down
$env:COMPOSE_FILE = "docker-compose.yml:e2e/test-gen/compose.yml:standalone/tetris/compose.yml:standalone/chess/compose.yml:../llm-msa-breakeven/mono/measure.override.yml"
docker compose up -d --build
python ..\llm-msa-breakeven\bench\preflight.py --workdir . --version mono --pc pc24
```
