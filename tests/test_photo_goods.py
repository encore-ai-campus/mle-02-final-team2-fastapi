"""사진 질문: 완제품 하나로 분석, 한국어 값, 내부 근거 표시 제거, 영유아용 번호 거르기."""

from final_team2_fastapi.service import photo_reader, trade_engine
from final_team2_fastapi.trade.engines.simple_project_graph.service import question_analysis_service as analysis
from final_team2_fastapi.trade.engines.simple_project_graph.service import trade_candidate_tree_service as tree
from final_team2_fastapi.trade.engines.simple_project_graph.service import trade_search_service as search

MILK = "품명: 영양증진용 우유\n재질·원재료: 우유, 탈지분유, 유당, 카제인 나트륨, 식용유\n용도: 영양증진"


def merged(goods: str, components: list[str], question: str, **presentation) -> list[str]:
    result = analysis.QuestionAnalysis(goods=goods, components=components, presentation=presentation)
    return analysis.merge_ingredients(result, question, components)


# ==============================================================
# 원재료로 나눈 분석이 완제품 하나가 되는지
# ==============================================================
def test_ingredients_become_one_goods():
    assert merged("영양증진용 우유", ["우유", "탈지분유", "유당", "카제인나트륨"], MILK) == ["영양증진용 우유"]


# ==============================================================
# 세트와 원재료 줄 밖의 구성품은 그대로 두는지
# ==============================================================
def test_sets_and_parts_outside_material_line_stay_apart():
    parts = ["컵", "접시"]
    assert merged("캠핑 식기 세트", parts, "품명: 캠핑 식기 세트\n재질·원재료: 컵, 접시") == parts
    assert merged("캠핑 식기", parts, "품명: 캠핑 식기\n재질·원재료: 스테인리스") == parts
    assert merged("캠핑 식기", parts, "컵과 접시를 담은 캠핑 식기") == parts
    assert merged("캠핑 식기", parts, "품명: 캠핑 식기\n재질·원재료: 컵, 접시", packaging="separate") == parts


# ==============================================================
# 병기한 일본어 원문이 지워지는지
# ==============================================================
def test_japanese_originals_are_removed():
    assert photo_reader.drop_foreign("우유(牛乳), 카제인나트륨(カゼインNa)") == "우유, 카제인나트륨"
    assert photo_reader.drop_foreign("유화제(대두 유래), 비타민(A, D)") == "유화제(대두 유래), 비타민(A, D)"
    assert photo_reader.drop_foreign("牛乳") == "牛乳"


# ==============================================================
# 근거 ID 가 출처명으로 바뀌고 모르는 ID 는 지워지는지
# ==============================================================
def test_internal_tags_are_not_shown():
    documents = [{"id": "RULE:30", "kind": "rule", "title": "관세율표 제4류 주"}]
    shown = trade_engine._readable("우유입니다 [RULE:30]. 확인이 필요합니다 [RULE:13].", documents)
    assert shown == "우유입니다 [제4류 주]. 확인이 필요합니다."


# ==============================================================
# 1901.10 은 영유아 대상일 때만 남는지
# ==============================================================
def test_infant_code_needs_infant_in_question():
    assert not search.allowed_for("190110", MILK)
    assert search.allowed_for("190110", "아기에게 먹이는 조제분유예요")
    assert search.allowed_for("190190", MILK)


# ==============================================================
# 밀크 물품은 액상·가루에 맞는 호가 빠지지 않는지
# ==============================================================
def test_milk_headings_are_filled():
    assert tree.milk_headings("영양증진용 우유", MILK, ["0402", "2106"]) == ["0401", "1901", "2202"]
    assert tree.milk_headings("영양증진용 우유", MILK + "\n형태: 가루", ["0402"]) == ["1901", "2106"]
    assert tree.milk_headings("우유 거품기", "우유 거품기", ["8509"]) == []
    assert tree.milk_headings("무선 이어폰", "무선 이어폰", ["0402"]) == []
