# mle-02-final-team2-fastapi
MLE 2기 최종 프로젝트 2팀 AI 서버 (Python FastAPI)


## 실행

Python 3.12 와 [uv](https://docs.astral.sh/uv/) 가 필요하다.

```bash
uv sync --locked
uv run mle-02-final-team2-fastapi   # http://127.0.0.1:8000/health
uv run pytest -q
```

- 주소를 바꾸려면 `.env.example` 을 `.env` 로 복사하고 `uv run --env-file .env mle-02-final-team2-fastapi` 로 실행한다.
- 이 서버에는 인증이 없다. 인증은 Java 서버가 담당하므로 `127.0.0.1` 에서만 수신한다.
- 주석 규칙: [docs/COMMENT_GUIDE.md](docs/COMMENT_GUIDE.md)

## 품목분류 엔진

`src/final_team2_fastapi/trade` 에 비교 대상 엔진 4개가 있다. 아직 HTTP API 에는 연결하지 않았다.

| 엔진 | 검색 저장소 | 안전 검사·검증 |
|---|---|---|
| `simple` | Oracle | 없음 |
| `simple_graph` | Neo4j | 없음 |
| `simple_project` | Oracle | 있음 |
| `simple_project_graph` (서비스 기본) | Neo4j | 있음 |

- 네 엔진이 같은 파일은 `trade/_shared/all`, 일부만 같은 파일은 `trade/_shared/<묶음>` 에 한 번만 둔다. 다른 파일만 `trade/engines/<엔진>` 에 있다.
- 엔진의 `__init__.py` 가 `_shared` 를 탐색 경로에 더하므로, 공용 파일도 그 엔진의 모듈로 import 된다. 공용 파일을 고치면 그 묶음을 쓰는 모든 엔진이 바뀐다.
- 엔진은 서로 import 하지 않는다. 메모리를 아끼려면 한 프로세스에 엔진 하나만 올린다 (색인까지 올리면 엔진마다 약 800MB).
- 접속에 필요한 환경변수는 `.env.example` 을 본다. Neo4j·Oracle 의 적재된 데이터가 있어야 동작한다.
- 질문 한 건마다 임베딩 API 를 호출한다. 실행 로그(`logs/`)에는 질문 원문이 남는다.

### 메모리가 작은 서버

`TRADE_KIWI_PROFILE=lite` 는 Kiwi 의 추가 사전·오타 사전을 끄고 작업 스레드를 1개만 쓴다. 골든셋 키워드 검색 상위 10건은 기본 설정과 같았고, 색인 생성은 느려진다. 메모리가 넉넉한 장비에서는 `full`(기본)을 쓴다.

서버 서비스 설정 예시는 [deploy/team2-ai.service](deploy/team2-ai.service) 다.

