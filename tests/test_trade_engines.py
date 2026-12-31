"""엔진 4개의 모든 모듈이 import 되는지, 같은 파일이 두 벌 있지 않은지 확인한다. 외부 접속은 하지 않는다."""

import hashlib
import importlib
from pathlib import Path

import pytest

TRADE = Path(__file__).resolve().parents[1] / "src" / "final_team2_fastapi" / "trade"
ENGINES = ("simple", "simple_graph", "simple_project", "simple_project_graph")


@pytest.mark.parametrize("engine", ENGINES)
def test_every_module_imports(engine: str) -> None:
    base = f"final_team2_fastapi.trade.engines.{engine}"
    package = importlib.import_module(base)
    names = {
        path.relative_to(root).with_suffix("").as_posix().replace("/", ".")
        for root in map(Path, package.__path__)
        for path in root.rglob("*.py")
        if path.name != "__init__.py"
    }

    assert names
    for name in sorted(names):
        importlib.import_module(f"{base}.{name}")


def test_no_duplicated_source_files() -> None:
    seen: dict[tuple[str, str], Path] = {}

    for root in [*(TRADE / "engines").iterdir(), *(TRADE / "_shared").iterdir()]:
        for path in root.rglob("*"):
            if not path.is_file() or path.name == "__init__.py" or "__pycache__" in path.parts:
                continue
            content = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            key = (path.relative_to(root).as_posix(), content)
            assert key not in seen, f"같은 파일이 두 곳에 있다: {seen.get(key)} / {path}"
            seen[key] = path
