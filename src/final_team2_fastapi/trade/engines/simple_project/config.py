"""simple_project 만 쓰는 상수입니다. 공통 상수는 trade/core/config.py 에 있습니다."""

# Oracle: 접속 값은 저장소 공통 ORACLE_* 환경변수 (common/oracle_db_session.py)
DB_SCHEMA = "TRADE_COMPLIANCE_ASSISTANT"  # 테이블 소유 스키마. SQL 에 명시한다
DENIED_DB_USERS = ("ADMIN",)              # 애플리케이션이 쓰면 안 되는 계정

# 로그 폴더 이름
LOG_MODULE = __name__.split(".")[-2]  # 패키지 이름이 곧 모듈 구분
