from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class MatrixInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matrix: list[list[Annotated[StrictInt, Field(ge=-10**9, le=10**9)]]] = Field(
        min_length=1, max_length=100, description="Квадратная матрица от 1×1 до 100×100."
    )

    @model_validator(mode="after")
    def check_square(self):
        if any(len(row) != len(self.matrix) for row in self.matrix):
            raise ValueError("Число элементов в каждой строке должно совпадать с числом строк.")
        return self


class MatrixResult(BaseModel):
    sum: int = Field(description="Сумма вне главной и побочной диагоналей.")


class MatrixResponse(BaseModel):
    data: MatrixResult


router = APIRouter(tags=["Лабораторная №3"])


@router.post("/matrix/off-diagonal-sum", response_model=MatrixResponse)
def off_diagonal_sum(body: MatrixInput):
    """Вычисляет сумму элементов вне обеих диагоналей."""
    size = len(body.matrix)
    total = sum(
        value
        for row_index, row in enumerate(body.matrix)
        for column_index, value in enumerate(row)
        if row_index != column_index and row_index + column_index != size - 1
    )
    return {"data": {"sum": total}}
