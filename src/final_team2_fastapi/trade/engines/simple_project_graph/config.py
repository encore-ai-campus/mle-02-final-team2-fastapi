"""simple_project_graph 만 쓰는 상수입니다. 공통 상수는 trade/core/config.py 에 있습니다."""

# 그래프 탐색
NEO4J_KEYS = ("URI", "USERNAME", "PASSWORD", "DATABASE")  # NEO4J_* 또는 TRADE_NEO4J_* 접속 값 이름
NEO4J_TIMEOUT = 10                                        # 접속·재시도 대기 상한(초)
MAX_GRAPH_START = 3                                       # 명시 연번이 없을 때 검색 사례에서 자동 선택할 시작점 상한
GRAPH_PATH_LIMIT = 10                                     # 탐색 하나가 가져오는 경로 수
MAX_GRAPH_CASES = 4                                       # 그래프로 새로 찾아 근거에 더하는 결정 수

# 로그 폴더 이름
LOG_MODULE = __name__.split(".")[-2]  # 패키지 이름이 곧 모듈 구분
