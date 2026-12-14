# 비교 대상 MSA

`SM-Finesse/commentengine`을 **고정 커밋** `ef8bac2`로 쓴다. 측정 중에 main이 바뀌어도 비교 대상은 바뀌지 않는다.

```bash
git clone https://github.com/SM-Finesse/commentengine.git commentengine
cd commentengine
git checkout ef8bac2
```

이 폴더 안에 commentengine 코드를 복사해 넣지 않는다. 고정 커밋으로 받아서 쓴다.

## 실행 전 확인

- 레포의 `.env`에는 체스 칩이 빠져 있고 가짜 생성 서버(test-gen)가 들어 있다. 측정할 때 쓰는 `.env`는 측정 일지에 적는다.
- 비교 대상 커밋을 바꿔야 하면 PI와 정하고, `README.md`와 `docs/settings-matrix.md`를 같이 고친다.
