from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^Q\d{2}$")
    category: Literal["direct", "conflict", "refusal", "degraded_scan"]
    building: Literal["MER", "CEM", "SER"]
    question: str = Field(min_length=10)
    should_refuse: bool
    expected_file: str | None
    expected_section: str | None
    expected_facts: list[str]

    @model_validator(mode="after")
    def fields_agree(self) -> Self:
        if self.should_refuse != (self.category == "refusal"):
            raise ValueError("should_refuse must be true exactly for refusal questions")
        if self.should_refuse:
            if self.expected_file or self.expected_section or self.expected_facts:
                raise ValueError("a refusal question has no expected source or facts")
            return self
        if not self.expected_file or not self.expected_facts:
            raise ValueError("an answerable question needs expected_file and facts")
        if not self.expected_file.startswith(self.building.lower() + "-"):
            raise ValueError("expected_file does not belong to the building")
        return self


def load_questions(path: Path) -> list[Question]:
    questions = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        try:
            questions.append(Question.model_validate_json(line))
        except ValidationError as error:
            raise ValueError(f"{path.name} line {number}: {error}") from error
    return questions
