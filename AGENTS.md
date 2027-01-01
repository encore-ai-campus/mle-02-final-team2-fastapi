# AGENTS.md — mle-02-final-team2-fastapi (Python FastAPI AI 서버)

사람과 AI 코딩 도구가 함께 읽는 작업 안내다. 이 저장소는 public 이다. 비밀값, DB 접속 정보, 내부 주소, 개인 이메일을 적지 않는다.

## 프로젝트 개요

MLE 2기 최종 프로젝트 2팀의 웹 서비스다. 주제별 기능은 아직 정해지지 않았고, 공통 뼈대와 로그인을 만들고 있다.

| 저장소 | 역할 |
|---|---|
| mle-02-final-team2-frontend | 화면 (Vue.js) |
| mle-02-final-team2-backend | API, 인증, DB (Spring Boot) |
| mle-02-final-team2-fastapi | AI 서버 (FastAPI). 백엔드가 중계해 호출한다 |

## 기술 구성과 로컬 실행

- Python 3.12, uv, FastAPI, Uvicorn, pytest.
- `uv sync --locked`, `uv run mle-02-final-team2-fastapi` → `http://127.0.0.1:8000/health`, `uv run pytest -q`
- 구조는 `router`(HTTP) → `service`(업무), 요청·응답은 `schemas`.
- 회원 인증은 하지 않는다. `/internal` 은 내부 토큰으로만 막는다. 다른 서버에서 부를 때는 HTTPS 나 사설망을 쓴다.

## 인증 구조

1. 화면이 Google Identity Services 로 구글 ID 토큰을 받는다.
2. `POST /api/auth/google` 로 백엔드에 보낸다.
3. 백엔드가 구글 공식 라이브러리로 서명, 대상(aud), 만료, 발급자를 검증한다.
4. 구글 `sub` 로 Oracle `TEAM2_MBR` 를 조회하고 없으면 가입시킨다.
5. 백엔드가 자체 JWT(HS256, 1시간, sub = 회원 ID)를 발급한다. 이후 API 는 `Authorization: Bearer` 로 인증한다.

- 화면은 토큰을 `sessionStorage` 에 둔다. 리프레시 토큰은 없고, 로그아웃은 브라우저에서 토큰을 버린다.
- Google Client Secret 은 쓰지 않는다. FastAPI 는 인증하지 않는다.

## DB 설계 규칙

백엔드 저장소 [AGENTS.md](https://github.com/encore-ai-campus/mle-02-final-team2-backend/blob/main/AGENTS.md) 의 DB 설계 규칙과 약어를 따른다.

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
- 배포는 Jenkins 에서 수동으로 실행한다. `main` 에 병합해도 자동 배포되지 않는다. 백엔드 변경이 필요한 화면은 백엔드를 먼저 배포한다.
