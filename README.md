# mle-02-final-team2-fastapi
MLE 2기 최종 프로젝트 2팀의 AI 서버 (Python FastAPI). 품목분류 질문을 받아 근거를 검색하고 LLM 으로 답을 만든다.

## 구조

```mermaid
flowchart LR
    V["Vue 화면<br/>frontend"] -->|REST + 자체 JWT| S["Spring Boot<br/>backend"]
    S -->|내부 토큰| F["FastAPI<br/>fastapi (이 저장소)"]
    F --> D[("Oracle / Neo4j")]
    F --> E["임베딩 서버"]
    F --> L["LLM"]
```

이 서버는 백엔드만 부른다.

## 폴더 구조

```
src/final_team2_fastapi/
  router/      HTTP 경로
  service/     작업 큐, LLM 선택, 응답 변환
  schemas/     요청·응답 모델
  trade/       품목분류 엔진 (common, _shared, engines)
tests/         pytest
tools/         벡터 적재 도구
database/      컬럼·인덱스 DDL
docs/          주석 가이드와 보고서
```


## 실행

Python 3.12 와 [uv](https://docs.astral.sh/uv/) 가 필요하다.

```bash
uv sync --locked
uv run mle-02-final-team2-fastapi   # http://127.0.0.1:8000/health
uv run pytest -q
```

- 주소를 바꾸려면 `.env.example` 을 `.env` 로 복사하고 `uv run --env-file .env mle-02-final-team2-fastapi` 로 실행한다.
- 회원 인증은 Java 서버가 담당한다. 이 서버는 `/internal` 요청의 내부 토큰만 확인한다. 기본 수신 주소는 `127.0.0.1` 이다.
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
- 질문 한 건마다 임베딩 서버를 호출한다. 실행 로그(`logs/`)에는 질문 원문이 남는다.

### 메모리가 작은 서버

`TRADE_KIWI_PROFILE=lite` 는 Kiwi 의 추가 사전·오타 사전을 끄고 작업 스레드를 1개만 쓴다. 골든셋 키워드 검색 상위 10건은 기본 설정과 같았고, 색인 생성은 느려진다. 메모리가 넉넉한 장비에서는 `full`(기본)을 쓴다.

## 검색 임베딩

`TRADE_EMBEDDING_MODEL` 하나로 질문 임베딩과 검색 대상이 함께 바뀐다.

| 값 | 질문 임베딩 | Oracle 컬럼 | Neo4j 인덱스 |
|---|---|---|---|
| `gemma` (기본) | EmbeddingGemma-300M (자체 서버, 768차원) | `EMBD_GEMMA` | `TCA_CHUNK_EMBD_GEMMA` |
| `openai` | text-embedding-3-small (유료, 1536차원) | `EMBEDDING` | `TCA_CHUNK_EMBEDDING` |

임베딩 서버는 llama.cpp 로 띄운다. 모델은 [ggml-org/embeddinggemma-300M-GGUF](https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF) 의 Q8_0 이다 (Gemma 이용 약관).

```bash
llama-server -m embeddinggemma-300M-Q8_0.gguf --embeddings -c 2048 -b 2048 -ub 2048 -ngl 0 --device none --host 127.0.0.1 --port 8091
```

- 서버가 없거나 호출이 실패하면 키워드·그래프 검색만으로 답하고 안내 문구를 붙인다.
- 문서를 다시 적재했거나 그래프를 다시 만들었으면 `tools/load_gemma_embeddings.py` 의 `load`, `neo4j` 를 다시 실행한다. 컬럼 DDL 은 `database/oracle/` 에 있다.
- 적재에 쓴 것과 같은 모델 파일로 질문을 임베딩해야 한다.

## 질문 API

백엔드만 부른다. `/internal` 요청에는 `X-Internal-Token` 헤더가 있어야 하고, 토큰이 32자 미만이면 서버가 뜨지 않는다.

| 요청 | 내용 |
|---|---|
| `POST /internal/v1/trade/jobs` | 질문 접수. `202` 와 `jobId` 를 돌려준다 |
| `GET /internal/v1/trade/sources` | 근거 자료의 출처와 이용 조건 |
| `GET /internal/v1/trade/jobs/{jobId}` | 상태(`QUEUED`, `RUNNING`, `DONE`, `FAILED`), 진행 단계, 결과 |
| `POST /internal/v1/trade/photos` | 사진 한 장(`image/jpeg` 본문, 1.5MB·긴 변 2048px 이하)에서 품명·재질·용도·규격·모델명을 읽는다 |

- 응답은 `{requestId, status, data, error}` 틀이며 `/health` 만 감싸지 않는다.
- 작업은 메모리에 두고 한 번에 하나씩 처리한다. 재시작하면 사라지고, 끝난 작업은 1시간 보관한다.
- `needsMoreFacts` 가 참이면 최종 답이 아니라 되묻는 상태다. `previousJobId` 와 함께 사실을 `question` 으로 보내거나, `items[].options` 에서 고른 번호를 `selectedCodes`(물품 ID → 번호)로 보낸다.
- 오류 코드: `UNAUTHORIZED`, `INVALID_REQUEST`, `BUSY`, `INVALID_SELECTION`, `JOB_NOT_FOUND`, `PREVIOUS_JOB_NOT_FOUND`, `SOURCES_UNAVAILABLE`. 작업 실패는 `failure.code` 로 `LLM_UNAVAILABLE`, `LLM_TIMEOUT`, `LLM_BUSY`, `OPENAI_LIMIT`, `MEMBER_REQUIRED`, `ENGINE_ERROR`.
- 설정은 `.env.example` 참고. 임베딩 모델은 LLM 과 따로 `TRADE_EMBEDDING_MODEL` 로 고른다.
- `/internal` 은 `X-Internal-Token` 이 맞아야 한다. 없거나 틀리면 `401` 이다. 다른 서버에서 부를 때는 토큰이 평문으로 오가지 않게 HTTPS 나 사설망을 쓴다.

되묻는 상태(`needsMoreFacts`)면 `items[].options` 의 번호를 `selectedCodes` 로 골라 이어 답한다. 관세율은 `evidence` 중 `kind=tariff` 의 `rates` 에 있고, 10자리를 고르면 답변 본문에도 붙는다.

번호를 고를 때는 `result.tree` 로 계층(류 → 호 → 소호 → 10자리)을 그릴 수 있다. `pick` 이 있는 노드만 고를 수 있고 `hints` 는 확인할 점이다. 사례 근거(`evidence`)에는 검색한 원문 `text` 가, 세율 근거에는 `territoryName` 이 담긴다.

기준일 연도의 한국 세율 자료가 아직 없으면 가장 최근 연도 자료를 쓰고, `notices` 와 답변에 안내를 붙인다(`evidence` 의 `fallbackYear`). 과거 연도는 대신하지 않는다.

### 사진 읽기

- 답변 LLM 설정과 관계없이 자체 GPU 서버만 쓴다. 사진은 저장하지 않고 로그에 남기지 않는다.
- 모델은 이미지 한 장을 약 256토큰으로 보므로 전체 1장과 네 조각으로 나눠 보낸다. 사진 한 장씩 처리한다.
- 글자가 거꾸로이거나 누운 사진은 틀린 글을 지어낼 수 있다. 화면에서 돌려서 보내고, 읽은 값은 사용자가 확인한다.
- 품명은 표시사항의 "제품명" 줄을 쓰고, 로고 글씨는 그 줄이 없을 때만 추정으로 쓴다.
- 응답의 `basis` 는 `READ`(적힌 글자) 또는 `GUESS`(추정·확실하지 않음)이다. `READ` 도 틀릴 수 있다.
- 확실하지 않은 항목은 토큰 확률(`logprobs`)로 가린다. 서버가 확률을 거절하면 한 번 더 읽어 두 값이 다른 항목을 `GUESS` 로 한다(장당 시간이 약 2배).

## OpenAI 사용량

| 대상 | 상한 | 넘으면 |
|---|---|---|
| 자체 GPU 서버 | 없음 | - |
| OpenAI 채팅 (옵션, 기본 끔) | 하루 전체와 회원별 (질문 수) | "오늘 사용량을 다 썼습니다" 안내. GPU 로 바꾸지 않음 |
| OpenAI 임베딩 (`TRADE_EMBEDDING_MODEL=openai`) | 하루 전체 (호출 수, 기본 1000) | 키워드·그래프 검색만으로 답하고 안내 문구 표시 |

- 채팅은 전체·회원별 상한이 둘 다 없으면 켤 수 없다(서버가 뜨지 않는다). 백엔드가 `X-Member-Id` 를 붙인 승인 회원 요청만 쓴다.
- 날짜(한국 시간)별 집계는 `logs/openai_usage.json` 에 남아 재시작해도 유지된다. 서버 프로세스 하나를 전제로 한다.
- 호출마다 회원 ID, 토큰 수, 예상 비용을 로그에 적는다. 안전 검사 호출은 검사 한 번을 한 줄로 적는다.
- `GET /internal/v1/trade/usage?days=7` 로 조회한다. 관리자 확인은 백엔드가 한다.

API 를 바꾸면 명세를 다시 만든다.

```bash
uv run python -c "import json,pathlib; from final_team2_fastapi.main import app; pathlib.Path('openapi.json').write_text(json.dumps(app.openapi(),ensure_ascii=False,indent=2)+chr(10),encoding='utf-8',newline=chr(10))"
```

## 환경 변수

값은 `.env` 에만 적고 저장소에 올리지 않는다. 전체 목록과 설명은 `.env.example` 을 본다.

| 묶음 | 이름 |
|---|---|
| 서버 | `APP_HOST`, `APP_PORT`, `TRADE_INTERNAL_TOKEN`, `TRADE_WARM_UP` |
| 엔진과 LLM | `TRADE_ENGINE`, `TRADE_LLM_PROVIDER`, `TRADE_LLM_FALLBACK_OPENAI`, `HYEMI_API_KEY`, `HYEMI_BASE_URL`, `HYEMI_MODEL`, `OPENAI_API_KEY` |
| 임베딩 | `TRADE_EMBEDDING_MODEL`, `TRADE_EMBEDDING_BASE_URL`, `TRADE_EMBEDDING_API_KEY` |
| 사용량 상한 | `TRADE_OPENAI_CHAT_DAILY_LIMIT`, `TRADE_OPENAI_CHAT_USER_DAILY_LIMIT`, `TRADE_OPENAI_EMBED_DAILY_LIMIT`, `TRADE_USAGE_FILE` |
| Oracle | `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN`, `ORACLE_WALLET_LOCATION`, `ORACLE_WALLET_PASSWORD` |
| Neo4j | `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` |
| 기타 | `TRADE_KIWI_PROFILE` |

## 테스트

```bash
uv run pytest -q
```

엔진, LLM, DB 는 대역으로 바꿔 외부 호출 없이 실행한다.

## 배포

배포는 Jenkins 에서 수동으로 실행한다. `main` 에 병합해도 자동으로 배포되지 않는다.
