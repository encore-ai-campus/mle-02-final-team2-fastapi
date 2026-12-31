# AGENTS.md — mle-02-final-team2-fastapi (Python FastAPI AI 서버)

사람과 AI 코딩 도구가 함께 읽는 작업 안내다. 이 저장소는 public 이다. 비밀값, DB 접속 정보, 내부 주소, 개인 이메일을 적지 않는다.

## 프로젝트 개요

MLE 2기 최종 프로젝트 2팀의 웹 서비스다. 주제별 기능은 아직 정해지지 않았고, 공통 뼈대와 로그인을 만들고 있다.

| 저장소 | 역할 | 로컬 경로 |
|---|---|---|
| mle-02-final-team2-frontend | 화면 (Vue.js) | `C:\mle-02-final-team2\mle-02-final-team2-frontend` |
| mle-02-final-team2-backend | API, 인증, DB (Spring Boot) | `C:\mle-02-final-team2\mle-02-final-team2-backend` |
| mle-02-final-team2-fastapi | AI 서버 (FastAPI). 백엔드가 중계해 호출한다 | `C:\mle-02-final-team2\mle-02-final-team2-fastapi` |

## 기술 구성과 로컬 실행

- Python 3.12, uv, FastAPI, Uvicorn, pytest.
- `uv sync --locked`, `uv run mle-02-final-team2-fastapi` → `http://127.0.0.1:8000/health`, `uv run pytest -q`
- 구조는 `router`(HTTP) → `service`(업무), 요청·응답은 `schemas`.
- 회원 인증은 하지 않는다. `/internal` 은 내부 토큰으로만 막는다. 다른 서버에서 부를 때는 HTTPS 나 사설망을 쓴다.

## 배포 구조 (2026-12-31 확인)

```text
팀 저장소 main ──(배포용 포크가 주기적으로 동기화)──> 포크 main ──> Cloudflare Pages ──> https://team2.nyangdrip.com
브라우저 ──> https://api.nyangdrip.com (Cloudflare 프록시) ──> 백엔드 서버(Spring Boot)
```

- **프론트 `main` 에 병합하면 운영에 자동 배포된다.** 백엔드 변경이 필요한 화면은 백엔드를 먼저 배포한다.
- Pages: 프로젝트 `mle-02-final-team2-frontend`, 빌드 `npm run build`, 출력 `dist`
- 백엔드는 별도 서버에서 실행한다 (Cloudflare Tunnel 을 쓰지 않는다). 저장소에 자동 배포 설정이 없다.
- FastAPI 는 외부에 노출돼 있지 않다.

## 인증 구조

1. 화면이 Google Identity Services 로 구글 ID 토큰을 받는다.
2. `POST /api/auth/google` 로 백엔드에 보낸다.
3. 백엔드가 구글 공식 라이브러리로 서명, 대상(aud), 만료, 발급자를 검증한다.
4. 구글 `sub` 로 Oracle `TEAM2_MBR` 를 조회하고 없으면 가입시킨다.
5. 백엔드가 자체 JWT(HS256, 1시간, sub = 회원 ID)를 발급한다. 이후 API 는 `Authorization: Bearer` 로 인증한다.

- 화면은 토큰을 `sessionStorage` 에 둔다. 리프레시 토큰은 없고, 로그아웃은 브라우저에서 토큰을 버린다.
- Google Client Secret 은 쓰지 않는다. FastAPI 는 인증하지 않는다.

## DB 설계 규칙 (요약)

**테이블을 먼저 설계해 확인받은 뒤 코드를 쓴다.** DDL 파일은 백엔드 저장소 `database/oracle/final_team2/` 에 둔다.

- 스키마 `FINAL_TEAM2`, 테이블 접두어 `TEAM2_`. 대문자와 밑줄만 쓰고 큰따옴표 식별자는 쓰지 않는다.
- 객체 이름: `PK_<테이블>`, `UK_<테이블>_<컬럼>`, `IDX_<테이블>_<컬럼>`, `SEQ_<테이블>`, `VW_<이름>`
- 컬럼은 표준 약어를 쓴다. 사전에 없는 약어는 먼저 아래 목록에 올리고 확인받는다.
- 모든 테이블에 PK 를 둔다. 식별자는 `<대상>_ID`, 타입 `VARCHAR2(20 CHAR)`. 자식 테이블은 부모 PK 전체를 앞쪽에 승계하고 이름·타입·길이를 같게 한다.
- 물리 FK 와 업무용 CHECK 는 만들지 않는다 (예외는 승인 필요). 관계는 문서에 적고 애플리케이션이 검증한다. 기본 제약은 PK, NOT NULL, 필요한 UNIQUE 다.
- 외부 시스템의 ID(예: 구글 `sub`)는 PK 로 쓰지 않고 일반 컬럼 + UNIQUE 로 둔다.
- 모든 테이블과 컬럼에 짧은 한글 명사형 `COMMENT ON` 을 단다.
- 관리 컬럼 4개를 마지막에 둔다: `CREATE_DATE`, `CREATE_USER_ID`, `UPDATE_DATE`, `UPDATE_USER_ID`. 모두 NOT NULL, 일시 기본값 `SYSTIMESTAMP`, 사용자 ID 는 애플리케이션이 넣는다.
- 업무 일자는 `VARCHAR2(8 BYTE)` `YYYYMMDD`, 유효기간은 `VALID_START_DATE`·`VALID_END_DATE`, 시각은 `TIMESTAMP WITH TIME ZONE`.
- DDL 은 스키마명을 명시하고 다시 실행해도 안전하게 쓴다 (`IF NOT EXISTS`). `DROP`, `TRUNCATE`, 전체 `DELETE` 는 하지 않는다.

### 채번

- 대리키는 `FINAL_TEAM2.FN_GET_BIZ_ID('<테이블>')` 를 INSERT 전에 명시 호출해 받는다. 형식 `YYYYMMDD_NNNNNN` (Asia/Seoul). 컬럼 DEFAULT 로 채번하지 않는다.
- 새 테이블에는 `SEQ_<테이블>` 을 `START WITH 1 INCREMENT BY 1 MINVALUE 1 MAXVALUE 99999999999 NOCYCLE NOCACHE NOORDER` 로 만든다.
- **NOCYCLE 예외 사유:** 원래 표준은 `CYCLE MAXVALUE 999999` 지만, 같은 날 999,999 건을 넘기면 같은 ID 가 다시 만들어진다. 번호를 다시 쓰지 않게 바꿨다. 100만 미만의 ID 형식은 같고, 그 이상은 번호가 늘어나며 20자를 넘지 않는다.

### 약어

| 용어 | 약어 | 용어 | 약어 |
|---|---|---|---|
| DOCUMENT | DOC | QUANTITY | QTY |
| LOCATION | LOC | AMOUNT | AMT |
| CLASSIFICATION | CLSF | CODE | CD |
| DECISION | DCSN | COMMON | CMN |
| EVIDENCE | EVD | GROUP | GRP |
| REFERENCE | REF | NAME | NM |
| INFORMATION | INFO | NUMBER | NO |
| DESCRIPTION | DESC | IDENTIFIER | ID |
| SEQUENCE | SEQ | | |

이 프로젝트에서 새로 쓴 약어: MEMBER=`MBR`, LOGIN=`LGN`, EMAIL=`EML`, SUBJECT=`SUB`

## 주석 가이드

전체 규칙은 [docs/COMMENT_GUIDE.md](docs/COMMENT_GUIDE.md) 를 따른다. 주석은 한글로 쓰고 비밀값과 개인정보는 적지 않는다.

## 브랜치·커밋 규칙

- `main` 에 직접 작업하지 않는다. `feature/<내용>`, `docs/<내용>` 처럼 브랜치를 만들고 PR 로 병합한다.
- 커밋 메시지는 `feat:`, `fix:`, `docs:`, `chore:` + 한글 설명.
- 성격이 다른 변경은 PR 을 나눈다.

## 작업 원칙

- 비밀값(Client Secret, DB 비밀번호, Wallet, JWT 키)을 커밋하지 않는다. 환경 변수나 저장소 밖 설정 파일을 쓴다.
- 테이블이 필요하면 설계와 DDL 확인이 코드보다 먼저다.
- 배포와 클라우드 설정 변경은 담당자 확인 후에 한다.
- 확인하지 않은 것을 완료로 적지 않는다.

## 인계 메모

**작업이 끝날 때마다 이 절을 갱신한다.**

### 현재 상태 (2026-12-31)

- 품목분류 엔진 4개(`src/final_team2_fastapi/trade`)와 내부 질문 API(`/internal/v1/trade`)를 넣었다. 외부에 배포·노출돼 있지 않고, 백엔드 중계는 아직 없다.
- 답변은 기본이 자체 GPU 서버다. OpenAI 채팅은 옵션(기본 끔)이며 상한이 필수다. OpenAI 임베딩을 골랐을 때는 하루 상한이 있다.
- 검색 임베딩 기본은 EmbeddingGemma(`TRADE_EMBEDDING_MODEL=gemma`, 컬럼 `EMBD_GEMMA`, Neo4j 인덱스 `TCA_CHUNK_EMBD_GEMMA`)다. `TCA_DOC_SEM_CHUNK` 890건을 적재했고 `TCA_DOC_CHUNK`(앱 미사용)는 컬럼만 있다. 결과는 [보고서](docs/reports/2026-12-31-embedding-gemma.md).
- gemma 는 별도 임베딩 서버(llama.cpp)가 떠 있어야 벡터 검색을 한다. 없으면 키워드·그래프만으로 답한다. 실행 방법은 README.

### 다음 할 일

1. 임베딩 서버를 운영·개발 환경에 띄우는 방법을 정하고 미니PC 메모리를 확인한다 (로컬 측정 약 270MB)
2. `.env` 의 `ORACLE_USER` 를 조회 전용 계정으로 되돌리고 `EMBD_GEMMA` 조회를 확인한다
3. 백엔드 중계 API 연결 (`TRADE_INTERNAL_TOKEN` 공유, 승인 회원의 `X-Member-Id` 전달, 사용량 조회는 관리자만)
4. 운영 서버에서 메모리와 응답 시간 확인
5. 미니PC 배포 때 운영에서는 `/docs`, `/openapi.json` 을 닫는다 (`/redoc` 포함)
6. 2027년 한국 관세율 자료를 적재한다. 그전까지는 2026년 자료를 "2027년 세율 자료 반영 전, 2026년 기준" 안내와 함께 보여 준다
   - 출처: 공공데이터포털 [15051179](https://www.data.go.kr/data/15051179/fileData.do) `관세청_품목번호별 관세율표` (공공누리 제1유형, 출처표시). 연간 갱신이며 다음 등록 예정일은 2027-01-31 (2026-12-16 확인). 2027-01-01 시행 탄력관세는 이 파일이 나오기 전까지 반영되지 않는다
   - 형식: XLSX. 열은 품목번호, 관세율구분, 관세율, 단위당세액, 기준가격, 적용국가구분, 용도세율구분, 적용개시일, 적용만료일. 받으면 열 이름·시트 구성·새 관세율구분 부호를 2026 파일과 먼저 대조한다
   - 도구: 이 저장소에 없고 원작업 아카이브(비공개)의 `data_pipeline` 에 있다. `load_tariff_data`(Oracle, 기본 dry-run, `--execute` 로 적재) → `verify_load` → `build_tca_graph`(Neo4j, 기본 dry-run)
   - 적재 전에 고칠 것: 적재기의 2026 고정값(시트 이름, 적용 연도, HSK 판본), HSK2027 판본과 원천 파일 등록, `data_usage_service.py` 의 `KR_TARIFF_PUBLISHED_AS_OF`
   - 주의: 기본 엔진은 Neo4j 에서 읽는다. `build_tca_graph --execute` 는 기존 `TCA_` 그래프가 없어야 실행되므로 백업 후 다시 만들지, 증분 적재를 만들지 먼저 정한다 (Neo4j 는 다른 데이터와 함께 쓴다)
   - 2027 이용 정책(`TARIFF_RATE`)은 Oracle·Neo4j 검증이 끝난 뒤에 등록한다. 등록되는 순간 2026년 대체 표시가 꺼지므로, 덜 적재된 상태로 등록하면 세율이 빈다
7. HS 코드를 직접 물었을 때 답변 본문에도 세율 숫자를 넣는다 (지금은 `evidence` 의 `rates` 에만 있다)
8. 2027년 자료를 적재할 때(1월 31일 공개 후) Neo4j 는 그래프 재생성과 증분 적재 중 무엇이 나은지 비교한다
