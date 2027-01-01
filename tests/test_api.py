from fastapi.testclient import TestClient     # 실제 애플리케이션 호출

from final_team2_fastapi.main import app      # 대상 애플리케이션

client = TestClient(app)                      # 테스트 클라이언트


# ==============================================================
# 상태 확인 API 응답
# ==============================================================
def test_health():
    response = client.get("/health")          # 상태 확인 호출
    assert response.status_code == 200        # 정상 응답
    assert response.json()["status"] == "UP"  # 상태 값
