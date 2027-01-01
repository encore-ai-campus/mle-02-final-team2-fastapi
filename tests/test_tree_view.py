"""번호 고르기 트리와 근거 원문이 응답에 담기는지 확인한다."""

from final_team2_fastapi.service import tariff_view, trade_engine                                                       # 응답 변환


# ==============================================================
# 트리 노드 하나 생성
# ==============================================================
def node(code, name, parent, groups=()):
    return {"code": code, "parent": parent, "name": name, "component": "I1", "groups": list(groups)}


# ==============================================================
# 류가 다른 호 두 개를 가진 번호 고르기 중간 결과 생성
# ==============================================================
def asking_result():
    nodes = [node("8518", "마이크로폰·스피커·헤드폰", "85"), node("851830", "헤드폰과 이어폰", "8518"),
             node("8518301000", "무선", "851830"), node("8518309000", "기타", "851830"),
             node("3926", "그 밖의 플라스틱 제품", "39"), node("392690", "기타", "3926")]
    item = {"item_id": "I1", "name": "무선 이어폰", "stage": "SUBHEADING", "status": "ASKING", "selected": {}}
    return {"status": "ANSWERED", "answer": "골라 주세요", "documents": [],
            "classification": {"items": [item], "questions": [], "tree": {"nodes": nodes, "questions": []}}}


# ==============================================================
# 트리의 최상위가 류이고 그 아래에 호·소호·10자리가 이어지는지
# ==============================================================
def test_tree_starts_at_chapter():
    item = trade_engine.to_view(asking_result()).tree["items"][0]
    assert [n["code"] for n in item["nodes"]] == ["제85류", "제39류"]                                                       # 호가 나온 순서 유지
    chapter = item["nodes"][0]
    assert chapter["label"] and chapter["pick"] == ""                                                                   # 류 이름은 있고 고를 수는 없음
    six = chapter["children"][0]["children"][0]
    assert six["pick"] == "851830"                                                                                      # 소호는 고를 수 있음
    assert [n["pick"] for n in six["children"]] == ["8518301000", "8518309000"]


# ==============================================================
# 트리가 없는 답변에는 tree 가 비어 있는지
# ==============================================================
def test_no_tree_without_candidates():
    assert trade_engine.to_view({"status": "ANSWERED", "answer": "답"}).tree is None


# ==============================================================
# 사례 근거에는 원문이, 세율 근거에는 영역 이름이 담기는지
# ==============================================================
def test_evidence_text_and_territory():
    case = tariff_view.evidence_view({"id": "C:1", "kind": "case", "title": "사례", "locator": "1", "text": "원문"})
    tariff = tariff_view.evidence_view({"id": "TARIFF:KOR:851830", "kind": "tariff", "title": "관세율", "locator": "",
                                        "territory_name": "한국", "text": "표", "rates": []})
    assert case["text"] == "원문"
    assert tariff["territoryName"] == "한국" and "text" not in tariff
