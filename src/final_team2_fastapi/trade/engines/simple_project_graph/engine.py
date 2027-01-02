"""simple_project_graph 의 구분 값."""

from final_team2_fastapi.trade.core.engine import Engine  # 공용 엔진 형

from .repository.trade_repository import TradeRepository  # 이 엔진의 저장소

ENGINE = Engine("simple_project_graph", TradeRepository, "neo4j")
