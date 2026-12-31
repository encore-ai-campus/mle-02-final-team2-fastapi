"""simple_project_graph 의 controller 모듈."""

from pathlib import Path

_SHARED = Path(__file__).resolve().parents[3] / "_shared"
# 이 패키지에 없는 모듈은 엔진이 함께 쓰는 묶음에서 찾는다. 모듈 이름은 엔진 패키지 아래가 된다.
__path__ += [str(_SHARED / name / "controller") for name in ("graph_basic_graph", "project", "all",)]
