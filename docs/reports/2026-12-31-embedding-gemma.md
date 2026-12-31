# 검색 임베딩을 EmbeddingGemma 로 전환 (2026-12-31)

## 요약

- 검색 임베딩 기본값을 `text-embedding-3-small`(OpenAI, 1536차원)에서 `EmbeddingGemma-300M`(자체 실행, 768차원)으로 바꿨다. `TRADE_EMBEDDING_MODEL=openai|gemma` 로 고른다.
- 앱이 쓰는 `TCA_DOC_SEM_CHUNK` 890건을 Oracle 과 Neo4j 에 적재하고 벡터 인덱스를 만들었다. 기존 컬럼, 속성, 인덱스는 그대로다.
- 골든 질문 117개의 정답 재현율은 벡터 검색 기준으로 Gemma 가 저장해 둔 OpenAI 결과보다 높았다.

## 데이터 변경

| 위치 | 추가한 것 |
|---|---|
| Oracle `TCA_DOC_SEM_CHUNK`, `TCA_DOC_CHUNK` | `EMBD_GEMMA VECTOR(768, FLOAT32)`, `EMBD_GEMMA_SRCH_TXT_HASH`, `EMBD_GEMMA_CRT_DT`, `EMBD_GEMMA_UPD_DT`, 컬럼 코멘트. `EMBEDDING` 은 코멘트만 바꿈 |
| Oracle 인덱스 | `IDX_TCA_DOC_SEM_CHUNK_EMBD_GEMMA` (HNSW, COSINE) |
| Neo4j `TCA_CHUNK` 890개 | `embd_gemma`, `embd_gemma_search_text_hash`, `embd_gemma_model`, `embd_gemma_created_at`, `embd_gemma_updated_at` |
| Neo4j 인덱스 | `TCA_CHUNK_EMBD_GEMMA` (768, cosine) |

- DDL: [database/oracle/trade_compliance_assistant/add_embd_gemma.sql](../../database/oracle/trade_compliance_assistant/add_embd_gemma.sql)
- `TCA_DOC_CHUNK` 853건은 앱이 쓰지 않아 컬럼만 추가했다. 적재와 벡터 인덱스는 하지 않았다.

## 적재

- 모델: ggml-org `embeddinggemma-300M-Q8_0.gguf` (SHA-256 `b5ce9d77…0d63`, 내려받은 뒤 일치 확인), llama.cpp `llama-server` CPU 실행
- 입력: `title: {문서 제목} | text: {CHUNK_BODY}`, 질문은 `task: search result | query: {질문}`. 해시는 이 입력의 SHA-256
- 속도: 건당 약 0.67초 (870건 586초), 32건마다 커밋. 다시 실행하면 890건 모두 건너뜀
- 원래 OpenAI 벡터의 입력(머리말 + 본문)과는 다르다. 원천 파일이 없어도 DB 값만으로 다시 만들 수 있게 했다

## 비교 (벡터 검색만, 정확 검색)

OpenAI 쪽은 키 만료 전에 저장한 질문별 상위 20개를 썼다.

판정 사례(`CLASSIFICATION_DECISION`), 정답이 있는 질문 94개(두 질문 세트 합계)

| 모델 | 재현율 @10 | 재현율 @20 | @10 에 정답이 하나 이상 | @20 에 하나 이상 |
|---|---|---|---|---|
| OpenAI 3-small | 0.745 | 0.809 | 74/94 | 79/94 |
| EmbeddingGemma | 0.968 | 0.972 | 92/94 | 93/94 |

해석 규정(`CLASSIFICATION_RULE`), 정답이 있는 질문 10개: 두 모델 모두 @10 0.800, @20 1.000.

두 모델 결과의 겹침 (117개 평균, Gemma 가 OpenAI 결과를 다시 찾은 비율)

| 대상 | @10 | @20 |
|---|---|---|
| 판정 사례 | 0.236 | 0.269 |
| 해석 규정 | 0.270 | 0.363 |

읽을 때 주의:

- 모델만 바꾼 비교가 아니다. 문서 입력의 머리말도 함께 바뀌었다.
- 실제 엔진은 벡터 순위와 키워드(BM25) 순위를 합친다. 최종 답의 품질은 따로 평가하지 않았다.
- 골든 질문은 적재 문서를 바탕으로 만든 것이라 실제 사용자 질문과 다를 수 있다.
- 규정 쪽은 표본이 10개라 차이를 말하기 어렵다.

## 동작 확인

- `gemma` + OpenAI 키를 비운 상태: API 로 1차 질문, 번호 선택 이어 답하기, 수입 관세 질문이 끝까지 동작. 두 Oracle·Neo4j 서비스 엔진 모두 768차원 질문 임베딩 사용
- `openai`: 두 엔진에서 1536차원 임베딩과 기존 컬럼·인덱스로 답변 (키 만료 전 실제 호출)
- 임베딩 호출이 실패하면 키워드·그래프 검색만으로 답하고 안내를 붙인다 (가짜 응답 테스트)
- 질문 임베딩 시간: 노트북 CPU 중앙값 0.056초, 최대 1.4초. 서버 메모리 약 270MB (작업 집합)
- 테스트 59개 통과

## 남은 일

- 운영(미니PC)과 개발 환경에 임베딩 서버를 띄워야 한다. 없으면 `gemma` 모드는 벡터 검색 없이 답한다. 메모리가 작은 서버라 FastAPI 와 함께 올릴 수 있는지 확인해야 한다
- 문서를 다시 적재하거나 Neo4j 그래프를 다시 만들면 `tools/load_gemma_embeddings.py` 의 `load`, `neo4j` 를 다시 실행한다. 원작업 아카이브의 그래프 생성 도구는 `embd_gemma` 를 모른다
- `.env` 의 `ORACLE_USER` 를 적재용 스키마 소유자에서 조회 전용 계정으로 되돌린다. 그 계정으로 새 컬럼이 조회되는지 확인한다
- 새 약어 `EMBD`, `SRCH`, `TXT`, `CRT`, `UPD`, `DT` 는 팀 약어 목록에 아직 없다
