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
