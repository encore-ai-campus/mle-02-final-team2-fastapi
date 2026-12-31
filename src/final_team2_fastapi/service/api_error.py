# ==============================================================
# 화면에 그대로 보여도 되는 코드와 문구를 가진 오류
# ==============================================================
class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
