"""관세율이 응답과 답변에 나오는지. 외부 호출은 없다."""

from final_team2_fastapi.service import tariff_view, trade_engine                                                       # 표시 서비스와 결과 변환
# 중간 답변 생성
from final_team2_fastapi.trade.engines.simple_project_graph.service.trade_candidate_tree_service import intermediate_answer

CODE = "8507602000"                                                                                                     # 시험용 국내 세번


# ==============================================================
# 시험용 세율 행 생성
# ==============================================================
def rate(value, agreement=None, name="기본세율", code=CODE):
    return {"national_code": code, "national_name": "전기차용", "rate_kind": agreement or "A", "rate_kind_name": name,
            "value": value, "raw": value, "agreement": agreement, "valid_start": "20260101", "valid_end": None,
            "validity": "VALID"}


# ==============================================================
# 번호가 정해진 시험용 엔진 결과 생성
# ==============================================================
def result(status="DONE"):
    document = {"id": "TARIFF:KOR:850760", "kind": "tariff", "title": "t", "locator": "l", "source_as_of": "20260211",
                "rates": [rate("8%"), rate("0%", "미국"), rate("0%", "EU"), rate("99%", code="8507603000")]}
    item = {"item_id": "I1", "name": "배터리", "stage": "DONE", "status": status,
            "selected": {"NATIONAL": {"code": CODE, "name": "전기차용"}}}
    return {"status": "ANSWERED", "answer": "고르신 번호예요.", "documents": [document], "classification": {"items": [item]}}


# ==============================================================
# 근거와 답변에 세율이 나오는지
# ==============================================================
def test_rates_in_evidence_and_answer():
    view = trade_engine.to_view(result())
    tariff = view.evidence[0]
    assert tariff["sourceAsOf"] == "2026-02-11" and tariff["territory"] == "KOR"
    assert tariff["rates"][0]["value"] == "8%" and tariff["rates"][0]["validStart"] == "2026-01-01"
    assert "8507.60-2000" in view.answer and "- 기본세율: 8%" in view.answer
    assert "- 협정세율 0%: 미국, EU" in view.answer and "2026-02-11" in view.answer
    assert "99%" not in view.answer                                                                                     # 다른 세번의 세율은 답변에 넣지 않는다


# ==============================================================
# 번호가 정해지기 전에는 답을 바꾸지 않는지
# ==============================================================
def test_answer_unchanged_until_code_is_decided():
    assert trade_engine.to_view(result("ASKING")).answer == "고르신 번호예요."
    assert tariff_view.with_rates("답", [], []) == "답"


# ==============================================================
# 되묻는 답이 번호 선택을 안내하는지
# ==============================================================
def test_asking_text_points_to_number_options():
    text = intermediate_answer({"items": [{"name": "배터리", "stage": "NATIONAL"}]})
    assert "아래 번호 중에서 골라 주세요" in text
