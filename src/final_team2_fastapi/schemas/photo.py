"""사진 읽기 응답 모델."""

from typing import Literal                                                                                            # 정해진 값만 받는 타입

from pydantic import Field                                                                                            # 필드 설명

from final_team2_fastapi.schemas.envelope import CamelModel                                                           # camelCase 직렬화

PhotoKind = Literal["DOCUMENT", "OBJECT", "UNREADABLE"]                                                               # 설명서·라벨, 물품, 알아볼 수 없음
FieldName = Literal["productName", "material", "use", "spec", "model"]                                                # 품명, 재질·원재료, 용도, 규격, 모델명


# ==============================================================
# 사진에서 얻은 항목 하나
# ==============================================================
class PhotoField(CamelModel):
    name: FieldName
    value: str
    basis: Literal["READ", "GUESS"] = Field(title="READ 는 적힌 글자를 읽은 값, GUESS 는 사진으로 추정한 값")


# ==============================================================
# 사진 한 장의 읽기 결과
# ==============================================================
class TradePhotoView(CamelModel):
    photo_kind: PhotoKind
    fields: list[PhotoField] = Field(default_factory=list)
