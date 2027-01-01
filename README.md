# mle-02-final-team2-fastapi

한국으로 수입할 물건의 품목번호(HS 코드)를 찾아보도록 돕는 서비스의 **AI 서버**예요. MLE 2기 최종 프로젝트 2팀이 만들었어요. (Python 3.12, FastAPI, LangGraph)

질문을 받으면 근거 자료를 찾고, LLM 으로 답을 만들고, 번호를 고를 트리를 만들어요. 사진에서 품명·재질·용도를 읽는 일도 해요. 답은 참고용이고 품목번호를 확정하지 않아요.

## 세 저장소는 이렇게 이어져요

```mermaid
flowchart LR
    U(["사용자"]) --> V["frontend<br/>Vue 화면"]
    V -->|"REST + 로그인 토큰"| S["backend<br/>Spring Boot"]
    S -->|"회원 정보"| O[("Oracle")]
    S -->|"내부 토큰"| F["fastapi<br/>AI 서버"]
    F -->|"근거 검색"| D[("Oracle / Neo4j")]
    F -->|"답변 생성"| L["LLM"]
```

| 저장소 | 하는 일 |
|---|---|
| [frontend](https://github.com/encore-ai-campus/mle-02-final-team2-frontend) | 화면. 로그인, 질문, 사진, 번호 고르기, 관리자 화면 |
| [backend](https://github.com/encore-ai-campus/mle-02-final-team2-backend) | 로그인과 권한 확인, 회원 DB, 질문·사진을 AI 서버에 전달 |
| [fastapi](https://github.com/encore-ai-campus/mle-02-final-team2-fastapi) | 근거 검색, LLM 으로 답 만들기, 사진 읽기 |

화면은 backend 만 부르고, fastapi 는 backend 만 불러요.

## 질문 하나가 지나가는 길

답을 만드는 데 시간이 걸려서, 먼저 접수 번호를 받고 끝날 때까지 2초마다 물어봐요.

```mermaid
sequenceDiagram
    participant V as Vue 화면
    participant S as Spring Boot
    participant F as FastAPI
    participant L as LLM
    V->>S: 질문 보내기
    S->>S: 승인 회원인지 확인
    S->>F: 질문 전달
    F-->>S: 접수 번호 (jobId)
    S-->>V: 접수 번호
    F->>F: 근거 검색
    F->>L: 근거를 주고 답 요청
    L-->>F: 답
    loop 끝날 때까지
        V->>S: 끝났나요?
        S->>F: 상태 확인
        F-->>S: 진행 단계 또는 결과
        S-->>V: 진행 단계 또는 결과
    end
```

## 핵심 흐름

### 질문에 답하기

```mermaid
flowchart LR
    Q["질문"] --> G["안전 검사"]
    G --> P["계획"]
    P --> R["검색<br/>키워드·벡터·그래프"]
    R --> U["규칙·세율 확인"]
    U --> A["답 작성"]
    A --> V["검증"]
    V --> O["출력 검사"]
```

- 위 그림은 단순화한 것이에요. 실제로는 감독(supervisor)이 다음에 할 일을 골라 각 담당(agent)에게 맡겨요.
- 세율 숫자는 DB 에서 조회한 값을 붙여요.
- 작업은 메모리에 두고 **한 번에 하나씩** 처리해요. 재시작하면 사라지고, 끝난 작업은 1시간 보관해요.

### 번호 고르기 트리

- `result.tree` 는 류(2자리) → 호(4자리) → 소호(6자리) → 10자리 계층이에요.
- 정보가 모자라면 `needsMoreFacts` 로 되물어요. 화면은 사실 문장이나 고른 번호(`selectedCodes`)를 `previousJobId` 와 함께 다시 보내요.

### 근거

- `badge` 는 근거가 얼마나 탄탄한지예요: `고시 일치`, `고시 유사`, `관세율표 기준`, `확인 필요`.
- `evidence` 에는 찾은 원문과 세율이 담겨요.
- 올해 한국 세율 자료가 아직 없으면 가장 최근 연도 자료를 쓰고 안내를 붙여요.

### 사진 읽기

- 자체 GPU 서버만 써요. 사진은 저장하지 않고 로그에 남기지 않아요.
- 전체 1장과 네 조각으로 나눠 읽어요.
- 각 값의 `basis` 는 `READ`(적힌 글자) 또는 `GUESS`(추정)예요. `READ` 도 틀릴 수 있어서 화면에서 사용자가 확인해요.
- 거꾸로이거나 누운 사진은 틀리게 읽을 수 있어요.

## 폴더 구조와 주요 파일

```
src/final_team2_fastapi/
  router/      HTTP 경로
  service/     작업 큐, LLM 선택, 사진 읽기, 응답 변환
  schemas/     요청·응답 모양
  trade/       품목분류 엔진
    engines/   엔진 4종
    _shared/   엔진끼리 같이 쓰는 파일
    common/    DB 접속, 임베딩, 로그
tests/         pytest
tools/         벡터 적재 도구
database/      컬럼 추가 SQL
docs/          주석 가이드와 보고서
```

| 먼저 볼 파일 | 내용 |
|---|---|
| `main.py` | 서버 시작점 |
| `router/trade_router.py` | 질문·사진 API |
| `service/trade_jobs.py` | 작업 접수와 실행 |
| `service/trade_engine.py` | 엔진 호출과 결과 모양 바꾸기 |
| `service/llm_select.py` | 어떤 LLM 을 쓸지 |
| `service/photo_reader.py` | 사진 읽기 |

## 품목분류 엔진

`TRADE_ENGINE` 으로 하나를 골라요.

| 엔진 | 검색 저장소 | 안전 검사·검증 |
|---|---|---|
| `simple` | Oracle | 없음 |
| `simple_graph` | Neo4j | 없음 |
| `simple_project` | Oracle | 있음 |
| `simple_project_graph` (기본) | Neo4j | 있음 |

엔진끼리는 서로 import 하지 않아요. `_shared` 의 파일을 고치면 그 파일을 쓰는 모든 엔진이 바뀌어요.

## 로컬에서 실행하기

Python 3.12 와 [uv](https://docs.astral.sh/uv/) 가 필요해요.

```bash
uv sync --locked
cp .env.example .env    # 값 채우기. TRADE_INTERNAL_TOKEN 은 32자 이상
uv run --env-file .env mle-02-final-team2-fastapi
# 확인: http://127.0.0.1:8000/health
```

- 내부 토큰이 없으면 서버가 뜨지 않아요.
- 질문에 답하려면 자료가 적재된 Oracle·Neo4j 와 LLM 서버가 있어야 해요.

### 임베딩 서버

`TRADE_EMBEDDING_MODEL=gemma`(기본)는 [EmbeddingGemma-300M](https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF) Q8_0 을 llama.cpp 로 띄워 써요(Gemma 이용 약관).

```bash
llama-server -m embeddinggemma-300M-Q8_0.gguf --embeddings -c 2048 -b 2048 -ub 2048 -ngl 0 --device none --host 127.0.0.1 --port 8091
```

- 임베딩 서버가 없으면 키워드·그래프 검색만으로 답하고 안내를 붙여요.
- 적재할 때와 같은 모델 파일로 질문을 임베딩해야 해요.
- `openai` 로 바꾸면 검색 컬럼과 인덱스도 함께 바뀌어요.

## 환경변수

아래는 **예시 값**이에요. 전체 목록과 설명은 `.env.example` 에 있어요.

| 이름 | 예시 |
|---|---|
| `APP_HOST`, `APP_PORT` | `127.0.0.1`, `8000` |
| `TRADE_INTERNAL_TOKEN` | `<32자 이상 임의 문자열>` |
| `TRADE_ENGINE` | `simple_project_graph` |
| `TRADE_LLM_PROVIDER`, `TRADE_LLM_FALLBACK_OPENAI` | `local`, `false` |
| `HYEMI_BASE_URL`, `HYEMI_API_KEY`, `HYEMI_MODEL` (자체 LLM 서버) | `https://llm.example.com/v1`, `<키>`, `<모델 이름>` |
| `OPENAI_API_KEY` | `<키>` |
| `TRADE_EMBEDDING_MODEL`, `TRADE_EMBEDDING_BASE_URL` | `gemma`, `http://127.0.0.1:8091/v1` |
| `TRADE_OPENAI_CHAT_DAILY_LIMIT`, `..._USER_DAILY_LIMIT` | `50`, `10` |
| `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN` | `<계정>`, `<비밀번호>`, `<접속 이름>` |
| `ORACLE_WALLET_LOCATION`, `ORACLE_WALLET_PASSWORD` | `/path/to/wallet`, `<비밀번호>` |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | `bolt://localhost:7687`, `<계정>`, `<비밀번호>`, `neo4j` |
| `TRADE_KIWI_PROFILE` | `full` (메모리가 작으면 `lite`) |
| `TRADE_WARM_UP` | `false` |

## 질문 API

backend 만 불러요. `/internal` 요청에는 `X-Internal-Token` 헤더가 있어야 해요.

| 요청 | 내용 |
|---|---|
| `POST /internal/v1/trade/jobs` | 질문 접수 (`202`, `jobId`) |
| `GET /internal/v1/trade/jobs/{jobId}` | 상태(`QUEUED`, `RUNNING`, `DONE`, `FAILED`)와 결과 |
| `GET /internal/v1/trade/sources` | 근거 자료의 출처 |
| `POST /internal/v1/trade/photos` | 사진 한 장 읽기 (JPEG, 1.5MB·긴 변 2048px 이하) |
| `GET /internal/v1/trade/usage` | OpenAI 사용량 |

API 를 바꾸면 `openapi.json` 을 다시 만들어요.

```bash
uv run python -c "import json,pathlib; from final_team2_fastapi.main import app; pathlib.Path('openapi.json').write_text(json.dumps(app.openapi(),ensure_ascii=False,indent=2)+chr(10),encoding='utf-8',newline=chr(10))"
```

## OpenAI 사용량

기본은 자체 GPU 서버라 상한이 없어요. OpenAI 를 켜면 하루 전체·회원별 상한이 **둘 다** 있어야 서버가 떠요. 임베딩을 `openai` 로 쓰면 하루 호출 상한을 넘은 뒤에는 키워드·그래프 검색만 해요.

## 테스트

```bash
uv run pytest -q
```

엔진, LLM, DB 를 대역으로 바꿔서 외부 호출 없이 돌아요.

## 말 풀이

| 말 | 뜻 |
|---|---|
| HS 코드(품목번호) | 수입 물건에 붙이는 번호. 한국은 10자리를 써요 |
| LLM | 글을 읽고 답을 쓰는 AI 모델 |
| 임베딩 | 글의 뜻을 숫자 목록으로 바꾼 것. 뜻이 가까운 자료를 찾을 때 써요 |
| 벡터 검색 | 임베딩이 가까운 자료 찾기 |
| 그래프 검색 | 자료끼리의 연결(Neo4j)을 따라 찾기 |
| 되묻기 | 번호를 가르는 정보가 모자라 사용자에게 묻는 것 |

## 배포

배포는 관리자가 Jenkins 로 수동 배포해요.
