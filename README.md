# mle-02-final-team2-fastapi

한국으로 수입할 물건의 품목번호(HS 코드, 수입 물건의 종류를 나타내는 번호)를 찾아보도록 돕는 서비스의 **AI 서버**입니다. MLE 2기 최종 프로젝트 2팀이 만들었습니다. (Python 3.12, FastAPI, LangGraph)

질문을 받으면 근거 자료를 찾고, LLM(글을 읽고 답을 쓰는 AI 모델)으로 답을 만들고, 번호를 고를 트리(단계별로 펼치는 목록)를 만듭니다. 사진에서 품명·재질·용도를 읽는 일도 합니다. 답은 참고용이며 품목번호를 확정하지 않습니다.

- **FastAPI**: Python 으로 API 서버(요청을 받아 결과를 돌려주는 프로그램)를 만드는 도구입니다.
- **LangGraph**: 여러 작업 단계의 순서를 정해 실행하는 도구입니다.

## 세 저장소의 연결

서비스는 화면, API 서버, AI 서버 세 저장소로 나뉘어 있습니다. 아래 그림은 사용자의 요청이 어느 순서로 전달되는지 보여 줍니다.

```mermaid
flowchart LR
    U(["사용자"]) --> V["frontend<br/>Vue 화면"]
    V -->|"REST + 로그인 토큰"| S["backend<br/>Spring Boot"]
    S -->|"회원 정보"| O[("Oracle")]
    S -->|"내부 토큰"| F["fastapi<br/>AI 서버"]
    F -->|"근거 검색"| D[("Oracle / Neo4j")]
    F -->|"답변 생성"| L["LLM"]
```

그림의 **Vue** 와 **Spring Boot** 는 화면과 API 서버를 만드는 도구이고, **REST** 는 웹 주소로 요청을 주고받는 방식입니다. **토큰**은 요청한 쪽을 확인하는 문자열입니다. **Oracle** 과 **Neo4j** 는 데이터베이스(DB)이며, Neo4j 는 자료끼리의 연결을 저장합니다.

각 저장소가 맡은 일은 아래 표와 같습니다. 이 문서는 세 번째 줄의 fastapi 를 설명합니다.

| 저장소 | 하는 일 |
|---|---|
| [frontend](https://github.com/encore-ai-campus/mle-02-final-team2-frontend) | 화면. 로그인, 질문, 사진, 번호 고르기, 관리자 화면 |
| [backend](https://github.com/encore-ai-campus/mle-02-final-team2-backend) | 로그인과 권한 확인, 회원 DB, 질문·사진을 AI 서버에 전달 |
| [fastapi](https://github.com/encore-ai-campus/mle-02-final-team2-fastapi) | 근거 검색, LLM 으로 답 만들기, 사진 읽기 |

화면은 backend 만 부르고, fastapi 는 backend 만 부릅니다. 이 서버는 사용자를 로그인시키지 않고, backend 가 보낸 내부 토큰(두 서버만 아는 값)을 확인합니다.

## 질문 하나가 지나가는 길

답을 만드는 데에는 시간이 걸립니다. 그래서 먼저 접수 번호를 주고, 끝날 때까지 상태를 물어보게 합니다.

```mermaid
sequenceDiagram
    participant V as Vue 화면
    participant S as Spring Boot
    participant F as FastAPI
    participant L as LLM
    V->>S: 질문을 보냅니다
    S->>S: 승인 회원인지 확인합니다
    S->>F: 질문을 전달합니다
    F-->>S: 접수 번호(jobId)를 줍니다
    S-->>V: 접수 번호를 줍니다
    F->>F: 근거를 검색합니다
    F->>L: 근거를 주고 답을 요청합니다
    L-->>F: 답을 줍니다
    loop 끝날 때까지
        V->>S: 끝났는지 묻습니다
        S->>F: 상태를 확인합니다
        F-->>S: 진행 단계 또는 결과를 줍니다
        S-->>V: 진행 단계 또는 결과를 줍니다
    end
```

## 핵심 흐름

### 질문에 답하기

아래 그림은 기본 엔진(품목분류를 하는 코드 묶음)의 단계를 단순화한 것입니다. 그림의 **벡터** 검색은 글의 뜻이 비슷한 자료를 찾는 방식이고, 이때 쓰는 **임베딩**은 글의 뜻을 숫자 목록으로 바꾼 것입니다.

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

1. 질문을 접수합니다. 처리가 밀렸을 때(대기와 처리 중을 합쳐 5건)는 받지 않아야 서버가 버팁니다.
2. 답에 쓸 LLM 을 고릅니다. 답변 서버가 꺼져 있으면 시작하기 전에 알려야 합니다.
3. 질문을 안전 검사합니다. AI 를 속이려는 말이나 범위 밖 질문을 걸러야 합니다.
4. 무엇을 찾을지 계획합니다. 질문마다 필요한 자료가 다르기 때문입니다.
5. 키워드·벡터·그래프로 검색합니다. 같은 단어, 비슷한 뜻, 연결된 자료를 각각 찾아야 빠뜨림이 줄어듭니다.
6. 분류 규칙과 세율을 확인합니다. 세율 숫자는 LLM 이 지어내지 않도록 DB 에서 조회한 값을 붙입니다.
7. 근거를 주고 답을 씁니다. 근거에 없는 말을 줄이기 위해서입니다.
8. 답을 검증합니다. 답이 근거와 다르면 다시 만들어야 합니다.
9. 출력 안전 검사를 합니다. 내보내면 안 되는 내용이 섞이지 않았는지 확인해야 합니다.

- 실제로는 감독(supervisor)이 상태를 보고 다음 담당(agent, 한 가지 일을 맡은 작업 단위)을 고릅니다. 그림의 순서가 항상 그대로는 아닙니다.
- 작업은 메모리에 두고 **한 번에 하나씩** 처리합니다. 서버 메모리가 작고 답변 서버의 동시 요청에 제한이 있기 때문입니다. 재시작하면 사라지고, 끝난 작업은 1시간 보관합니다.

### 번호 고르기 트리

1. 질문에 맞는 후보 번호를 모읍니다. 한 번호로 단정할 수 없기 때문입니다.
2. `result.tree` 에 류(2자리) → 호(4자리) → 소호(6자리) → 10자리 계층으로 담습니다. 사용자가 큰 분류부터 좁혀 가게 하기 위해서입니다.
3. 정보가 모자라면 `needsMoreFacts` 로 되묻습니다. 번호를 가르는 사실을 모르면 틀릴 수 있기 때문입니다.
4. 화면이 사실 문장이나 고른 번호(`selectedCodes`)를 `previousJobId` 와 함께 다시 보냅니다. 앞의 검색과 선택에 이어서 처리하기 위해서입니다.
5. 고른 번호를 검토합니다. 고른 번호가 조건에 맞는지 확인해야 합니다.

### 근거

1. 찾은 원문과 세율을 `evidence` 에 담습니다. 사용자가 답을 직접 확인할 수 있어야 합니다.
2. `badge` 로 근거가 얼마나 탄탄한지 표시합니다(`고시 일치`, `고시 유사`, `관세율표 기준`, `확인 필요`). 믿을 정도를 알려야 하기 때문입니다.
3. 올해 한국 세율 자료가 아직 없으면 가장 최근 연도 자료를 쓰고 안내를 붙입니다. 어느 해의 값인지 알 수 있어야 합니다.

### 사진 읽기

1. JPEG 한 장(1.5MB, 긴 변 2048px 이하)인지 확인합니다. 큰 그림은 메모리를 많이 씁니다.
2. 전체 1장과 네 조각으로 나눕니다. 모델은 그림을 줄여서 보기 때문에 나누어야 작은 글씨를 읽습니다.
3. 자체 GPU 서버(그래픽 처리 장치가 있는 서버)에만 보냅니다. 사진을 외부 API 로 보내지 않기 위해서입니다.
4. 각 값의 `basis` 를 `READ`(적힌 글자) 또는 `GUESS`(추정)로 표시합니다. 확실하지 않은 값을 구별해야 합니다.
5. 결과를 돌려주고 사용자가 화면에서 확인합니다. `READ` 도 틀릴 수 있고, 거꾸로이거나 누운 사진은 특히 그렇습니다.

사진은 저장하지 않고 로그(서버의 동작 기록)에 남기지 않습니다.

## 폴더 구조

소스 코드는 `src/final_team2_fastapi/` 아래에 있습니다. 아래는 전체 모습이고, 이어서 폴더를 하나씩 설명합니다. 그림에 나오는 말은 다음과 같습니다.

- **HTTP**: 웹에서 요청과 응답을 주고받는 통신 규칙입니다.
- **큐**: 처리할 작업을 차례대로 세워 두는 대기 줄입니다.
- **pytest**: Python 코드를 자동으로 시험하는 도구입니다.
- **적재**: 자료를 데이터베이스에 넣는 일입니다.
- **SQL**: 데이터베이스에 저장이나 조회를 시키는 언어입니다.

```
src/final_team2_fastapi/
  router/      HTTP 경로
  service/     작업 큐, LLM 선택, 사진 읽기, 응답 변환
  schemas/     요청·응답 모양
  trade/       품목분류 엔진
    engines/   엔진 2종
    core/      엔진끼리 같이 쓰는 파일
    common/    DB 접속, 임베딩, 로그
tests/         pytest
tools/         벡터 적재 도구
database/      컬럼 추가 SQL
docs/          주석 가이드와 보고서
```

맨 위의 `main.py` 는 서버를 시작하고, `exception_handlers.py` 는 오류 응답의 모양을 맞춥니다.

### router: 요청 받기

주소별로 요청을 받아 `service` 에 넘깁니다.

| 파일 | 역할 |
|---|---|
| `trade_router.py` | 질문, 작업 조회, 사진, 출처, 사용량 API 입니다 |
| `health_router.py` | `GET /health` 상태 확인입니다 |

**다른 폴더와의 연결:** 요청과 응답의 모양은 `schemas`, 실제 처리는 `service` 가 맡습니다. 내부 토큰 확인은 라우터(주소별로 요청을 받는 코드)에 오기 전에 `service/internal_auth.py` 가 합니다.

요청은 다음 순서로 지나갑니다.

1. `internal_auth` 가 요청 ID 를 붙이고, `/internal` 요청이면 내부 토큰을 확인합니다.
2. 라우터가 `schemas` 의 모양에 맞는지 확인합니다.
3. `service` 의 함수를 부릅니다.
4. 결과를 공통 응답에 담아 돌려줍니다.

### service: 처리와 판단

작업 관리, LLM 선택, 엔진 호출, 사진 읽기를 맡습니다.

| 파일 | 역할 |
|---|---|
| `trade_jobs.py` | 작업을 접수해 하나씩 실행합니다 |
| `trade_engine.py` | 설정한 엔진을 부르고 결과를 API 모양으로 바꿉니다 |
| `llm_select.py` | 어떤 LLM 을 쓸지 정합니다 |
| `photo_reader.py` | 사진에서 항목을 읽습니다 |
| `tariff_view.py` | 세율 근거를 응답 모양으로 바꿉니다 |
| `usage.py` | OpenAI 사용량을 응답 모양으로 바꿉니다 |
| `internal_auth.py` | 내부 토큰을 확인합니다 |
| `api_error.py` | 화면에 보여도 되는 오류를 정의합니다 |

**다른 폴더와의 연결:** `router` 가 부르고, `trade_engine.py` 를 거쳐 `trade/engines` 를 실행합니다.

질문 작업은 다음 순서로 지나갑니다.

1. `trade_jobs` 가 앞 작업과 대기 수를 확인하고 접수 번호를 만듭니다.
2. 작업 차례가 오면 `llm_select` 가 LLM 을 고릅니다.
3. `trade_engine` 이 엔진을 실행합니다.
4. 결과나 실패를 작업에 적어 둡니다.
5. 조회 요청이 오면 `trade_engine` 과 `tariff_view` 가 응답 모양으로 바꿉니다.

### schemas: 요청·응답 모양

주고받는 데이터의 항목과 형식을 정합니다. JSON(데이터를 글로 적는 형식)의 이름은 camelCase(`jobId` 처럼 단어 첫 글자를 대문자로), Python 안에서는 snake_case(`job_id`)를 씁니다.

| 파일 | 역할 |
|---|---|
| `envelope.py` | 공통 응답과 오류의 모양입니다 |
| `trade.py` | 질문 요청, 작업 결과, 출처의 모양입니다 |
| `photo.py` | 사진 읽기 결과의 모양입니다 |
| `usage.py` | 사용량의 모양입니다 |
| `health.py` | 상태 확인 응답입니다 |

**다른 폴더와의 연결:** `router` 와 `service` 가 함께 씁니다. 요청이 들어올 때 검사에 쓰이고, 나갈 때 응답을 만드는 데 쓰입니다.

### trade/engines: 품목분류 엔진

질문 하나를 받아 근거를 찾고 답과 트리를 만듭니다. `TRADE_ENGINE` 으로 하나를 고릅니다. 검색 저장소가 다르고, 안전 검사·검증은 둘 다 합니다.

| 엔진 | 검색 저장소 | 안전 검사·검증 |
|---|---|---|
| `simple_project` | Oracle | 있음 |
| `simple_project_graph` (기본) | Neo4j | 있음 |

`simple`, `simple_graph`(검사 없는 엔진)는 삭제했습니다. 네 엔진이 모두 있는 마지막 코드는 태그 `engines-4-archive` 에 있습니다.
옛 엔진은 공용 코드와 함께 동작하므로 폴더만 가져오지 말고 태그 시점 전체를 꺼냅니다. DB·Neo4j 데이터와 서버 설정은 태그에 없습니다.

```bash
git fetch origin tag engines-4-archive
git switch -c restore-engines engines-4-archive
```

기본 엔진의 주요 파일은 아래와 같습니다.

| 파일 | 역할 |
|---|---|
| `controller/trade_graph_controller.py` | 필요한 객체를 조립하고 실행합니다 |
| `service/trade_workflow_service.py` | LangGraph 로 단계를 연결합니다 |
| `service/trade_supervisor_service.py` | 다음에 일할 담당을 규칙으로 고릅니다 |
| `service/trade_planner_service.py` | 질문을 분석해 계획을 세웁니다 |
| `service/trade_graph_search_service.py` | 그래프의 연결을 따라 찾습니다 |
| `service/trade_answer_service.py` | 근거로 답을 만듭니다 |
| `service/trade_verification_service.py` | 답이 근거와 맞는지 판정합니다 |
| `repository/trade_repository.py` | Neo4j 에서 자료를 읽습니다 |
| `model/` | 단계 사이에 주고받는 상태와 결과의 형식입니다 |
| `engine.py` | 엔진 이름, 저장소, DB 종류를 알려 줍니다 |
| `config.py`, `main.py` | 이 엔진만 쓰는 상수, 명령줄 실행입니다 |

**다른 폴더와의 연결:** `service/trade_engine.py` 가 부릅니다. 두 엔진이 같은 코드를 쓰는 부분은 `core`, DB 접속과 임베딩은 `common` 에 있습니다. 엔진끼리는 서로 import(다른 파일의 코드를 가져다 쓰기)하지 않습니다.

기본 엔진에서 질문은 다음 순서로 지나갑니다.

1. controller 가 객체를 조립합니다.
2. workflow 가 입력 안전 검사를 합니다.
3. supervisor 가 planner, 검색, 그래프, 규칙, 세율 조회 담당을 필요한 만큼 차례로 고릅니다.
4. 답변 담당이 답을 만들고 검증 담당이 판정합니다.
5. 출력 안전 검사를 하고 결과를 돌려줍니다.

### trade/core: 엔진 공용 코드

두 엔진이 같이 쓰는 코드입니다. 일반 패키지이므로 `final_team2_fastapi.trade.core` 로 가져다 씁니다.

| 주요 파일 | 역할 |
|---|---|
| `engine.py` | 지금 실행 중인 엔진을 기억합니다 |
| `config.py` | 공통 상수와 로그 경로입니다 |
| `performance.py`, `tracing.py`, `detail_log.py` | 처리 시간 기록, 실행 추적, 상세 로그입니다 |
| `llm_provider.py` | 답변 LLM 접속 설정입니다 |
| `service/trade_search_service.py` | 결정 사례와 규정을 검색합니다 |
| `service/trade_classification_stage_service.py` | 류 → 호 → 소호 → 10자리 단계 전환을 정합니다 |
| `service/trade_candidate_tree_service.py` | 번호 고르기 트리를 만듭니다 |
| `service/trade_guard_service.py` | 질문·자료·답변의 안전 검사를 합니다 |
| `model/` | 두 엔진이 같이 쓰는 자료 형식입니다 |

**다른 폴더와의 연결:** 두 엔진과 `service` 가 부릅니다. `core` 의 파일을 고치면 두 엔진이 모두 바뀝니다.

공용 코드는 로그 폴더, 추적 이름, 저장소를 실행 중인 엔진에서 얻습니다. 새 진입점을 만들 때는 그 함수에 `@ENGINE.bound` 를 붙입니다.
붙이지 않으면 "실행 중인 엔진이 정해지지 않았어요" 오류가 납니다. 캐시를 새로 둘 때는 키에 엔진 이름을 넣습니다.

### trade/common: DB 접속, 임베딩, 사용량, 로그

엔진과 관계없이 쓰는 바탕 코드입니다.

| 파일 | 역할 |
|---|---|
| `oracle_db_session.py`, `neo4j_db_session.py`, `neo4j_connection.py` | DB 에 접속해 조회합니다 |
| `query_session.py` | DB 조회의 공통 약속입니다 |
| `embedding.py` | 질문을 임베딩으로 바꿉니다 |
| `openai_usage.py` | OpenAI 하루 상한과 사용량을 관리합니다 |
| `kiwi_profile.py` | 한국어 형태소(말의 최소 단위) 분석기 설정입니다 |
| `query_logger.py`, `query_log_config.py` | DB 조회 로그입니다 |
| `background_loop.py` | 비동기(결과를 기다리는 동안 다른 일을 하는 방식) 라이브러리를 실행합니다 |

**다른 폴더와의 연결:** 엔진과 `service` 가 부릅니다.

요청이 검색 단계에 오면 질문을 `embedding.py` 로 바꾸고, DB 세션 파일로 조회합니다.

### tests, tools, database, docs

서버 실행 중에는 요청이 지나지 않는 폴더입니다.

| 위치 | 역할 |
|---|---|
| `tests/` | 자동 테스트입니다. 가짜 엔진·LLM·DB 를 씁니다 |
| `tools/load_gemma_embeddings.py` | 자료의 임베딩을 DB 에 넣습니다 |
| `database/` | 임베딩 컬럼을 추가하는 SQL 입니다 |
| `docs/` | 주석 가이드와 임베딩 전환 보고서입니다 |

## 로컬에서 실행하기

로컬 실행은 내 컴퓨터에서 서버를 띄워 보는 것입니다. Python 3.12 와 [uv](https://docs.astral.sh/uv/)(Python 패키지 설치 도구)가 필요합니다.

```bash
uv sync --locked
cp .env.example .env    # 값을 채웁니다. TRADE_INTERNAL_TOKEN 은 32자 이상이어야 합니다
uv run --env-file .env mle-02-final-team2-fastapi
# 확인: http://127.0.0.1:8000/health
```

- 내부 토큰이 없으면 서버가 뜨지 않습니다.
- 질문에 답하려면 자료가 적재된 Oracle·Neo4j 와 LLM 서버가 있어야 합니다.

## 비밀 설정 파일

> **주의:** 비밀 설정 파일(`.env`)과 DB 접속 파일은 절대 커밋하지 마십시오. 저장소는 누구나 볼 수 있습니다.

환경 변수(프로그램 밖에서 넣어 주는 설정 값)는 `.env` 파일에 적습니다.

1. 저장소 최상위 폴더에서 `.env.example` 을 `.env` 로 복사합니다. `.env` 는 `.gitignore`(커밋에서 빼는 목록)에 있습니다.
2. 아래 표의 값을 채웁니다. DB 접속 정보는 팀장에게 받습니다.
3. 실행 명령의 `--env-file .env` 가 이 파일을 가리킵니다. 다른 위치에 두었다면 그 경로를 적습니다.

### 환경 변수

예시는 모두 **가짜 값**입니다. 전체 항목은 `.env.example` 에 있습니다.

| 이름 | 용도 | 값을 받는 곳 | 가짜 예시 | 없으면 |
|---|---|---|---|---|
| `TRADE_INTERNAL_TOKEN` | backend 확인 | 팀장. 로컬은 직접 만들어 backend 와 같게 합니다 | `<32자 이상 임의 문자열>` | 서버가 뜨지 않습니다 |
| `APP_HOST`, `APP_PORT` | 서버가 받는 주소와 포트 | 기본값 | `127.0.0.1`, `8000` | `127.0.0.1` 과 `8000` 을 씁니다 |
| `TRADE_ENGINE` | 요청에 엔진이 없을 때의 엔진 | 기본값 | `simple_project_graph` | 기본 엔진을 씁니다 |
| `TRADE_WORKERS` | 동시에 처리하는 질문 수 | 기본값 | `1` | `1` 입니다 |
| `TRADE_LLM_PROVIDER` | 답변 LLM 종류 | 기본값 | `local` | `local`(자체 서버)입니다 |
| `TRADE_LLM_FALLBACK_OPENAI` | 자체 서버가 꺼지면 OpenAI 사용 | 팀장에게 확인 | `false` | 넘기지 않습니다 |
| `HYEMI_BASE_URL`, `HYEMI_API_KEY`, `HYEMI_MODEL` | 자체 LLM 서버 접속 | 팀장 | `https://llm.example.com/v1`, `<키>`, `<모델 이름>` | 답변 서버를 쓸 수 없다고 안내합니다 |
| `OPENAI_API_KEY` | OpenAI 를 쓸 때의 키 | 팀장 | `<키>` | OpenAI 를 쓸 수 없습니다 |
| `TRADE_OPENAI_CHAT_DAILY_LIMIT`, `TRADE_OPENAI_CHAT_USER_DAILY_LIMIT` | 전체·회원별 하루 상한 | 팀장에게 확인 | `50`, `10` | OpenAI 채팅을 켰다면 서버가 뜨지 않습니다 |
| `TRADE_EMBEDDING_MODEL` | 임베딩 모델 | 기본값 | `gemma` | `gemma` 입니다 |
| `TRADE_EMBEDDING_BASE_URL`, `TRADE_EMBEDDING_API_KEY` | 임베딩 서버 접속 | 로컬은 비워 둡니다 | `http://127.0.0.1:8091/v1`, `<키>` | 로컬 기본 주소를 씁니다 |
| `TRADE_OPENAI_EMBED_DAILY_LIMIT` | OpenAI 임베딩 하루 상한 | 기본값 | `1000` | `1000` 입니다 |
| `TRADE_KIWI_PROFILE` | 형태소 분석기 크기 | 기본값 | `full` | `full` 입니다. 메모리가 작으면 `lite` 를 적습니다 |
| `TRADE_WARM_UP` | 시작할 때 색인 올리기 | 기본값 | `false` | 첫 질문 때 올립니다 |
| `TRADE_OPENAI_CHAT_INPUT_USD_PER_1M` 등 단가 3개 | 예상 비용 계산 | `.env.example` | `0.00` | 비용이 unknown 으로 남습니다 |
| `TRADE_MLFLOW_ENABLED`, `LANGFUSE_TRACING_ENABLED` | 실행 추적 도구 | 기본값(끔) | `0`, `false` | 추적 설정이 없으면 기록을 보내지 않습니다 |

## 임베딩 서버

`TRADE_EMBEDDING_MODEL=gemma`(기본)는 [EmbeddingGemma-300M](https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF) Q8_0 을 llama.cpp(모델을 내 컴퓨터에서 실행하는 도구)로 띄워 씁니다(Gemma 이용 약관).

```bash
llama-server -m embeddinggemma-300M-Q8_0.gguf --embeddings -c 2048 -b 2048 -ub 2048 -ngl 0 --device none --host 127.0.0.1 --port 8091
```

- 임베딩 서버가 없으면 키워드·그래프 검색만으로 답하고 안내를 붙입니다.
- 적재할 때와 같은 모델 파일로 질문을 임베딩해야 합니다. 모델이 다르면 숫자를 비교할 수 없습니다.
- `openai` 로 바꾸면 검색 컬럼과 인덱스(빠르게 찾기 위한 색인)도 함께 바뀝니다.

## 질문 API

backend 만 부릅니다. `/internal` 요청에는 `X-Internal-Token` 헤더(요청에 붙이는 부가 정보)가 있어야 합니다.

| 요청 | 내용 |
|---|---|
| `POST /internal/v1/trade/jobs` | 질문 접수 (`202`, `jobId`) |
| `GET /internal/v1/trade/jobs/{jobId}` | 상태(`QUEUED`, `RUNNING`, `DONE`, `FAILED`)와 결과 |
| `GET /internal/v1/trade/sources` | 근거 자료의 출처 |
| `POST /internal/v1/trade/photos` | 사진 한 장 읽기 |
| `GET /internal/v1/trade/usage` | OpenAI 사용량 |

- 접수할 때 `engine` 에 `simple_project_graph`(Neo4j) 또는 `simple_project`(Oracle)를 고를 수 있습니다. 이어 묻기는 앞 작업의 엔진으로 답합니다.
- 끝난 작업에는 처리 시간(`elapsedSeconds`)과 LLM·임베딩 호출 목록(`usage`: 제공처, 모델, 용도, 토큰, 시간, 성공 여부)이 담깁니다. 질문과 답의 원문은 담지 않습니다.

API 를 바꾸면 API 명세 파일 `openapi.json` 을 다시 만듭니다.

```bash
uv run python -c "import json,pathlib; from final_team2_fastapi.main import app; pathlib.Path('openapi.json').write_text(json.dumps(app.openapi(),ensure_ascii=False,indent=2)+chr(10),encoding='utf-8',newline=chr(10))"
```

## OpenAI 사용량

기본은 자체 GPU 서버라 상한이 없습니다. OpenAI 를 켜면 비용이 들기 때문에 하루 전체·회원별 상한이 **둘 다** 있어야 서버가 뜹니다. 임베딩을 `openai` 로 쓰면 하루 호출 상한을 넘은 뒤에는 키워드·그래프 검색만 합니다.

## 테스트

코드를 고친 뒤 기존 동작이 깨지지 않았는지 확인합니다.

```bash
uv run pytest -q
```

엔진, LLM, DB 를 대역(가짜)으로 바꿔서 외부 호출 없이 실행됩니다.

## 말 풀이

이 문서에 자주 나오는 말을 모았습니다.

| 말 | 뜻 |
|---|---|
| HS 코드(품목번호) | 수입 물건에 붙이는 번호입니다. 한국은 10자리를 씁니다 |
| LLM | 글을 읽고 답을 쓰는 AI 모델입니다 |
| 임베딩 | 글의 뜻을 숫자 목록으로 바꾼 것입니다 |
| 벡터 검색 | 임베딩이 가까운 자료를 찾는 것입니다 |
| 그래프 검색 | 자료끼리의 연결(Neo4j)을 따라 찾는 것입니다 |
| 되묻기 | 번호를 가르는 정보가 모자라 사용자에게 묻는 것입니다 |

## 배포

배포는 만든 프로그램을 운영 서버에 올리는 일입니다. 관리자가 Jenkins(배포 작업을 실행하는 도구)로 수동 배포합니다.
