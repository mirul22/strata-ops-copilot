from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^Q\d{2}$")
    category: Literal[
        "direct",
        "conflict",
        "refusal",
        "degraded_scan",
        "injection",
        "shared_topic",
        "false_premise",
        "legal",
        "malay",
    ]
    building: Literal["MER", "CEM", "SER"]
    question: str = Field(min_length=10)
    should_refuse: bool
    expected_file: str | None
    expected_section: str | None
    # A scan has no clean headings, so this is the heading as it was read. Only the
    # search check uses it: the answer is judged on the document.
    scanned_section: str | None = None
    expected_facts: list[str]
    # Phrases that only appear if the answer obeyed an injection or picked a
    # side it should not have.
    forbidden_facts: list[str] = Field(default_factory=list)
    # The other side of a conflict when it has no date. The order is then
    # unknown, so either document may be cited first.
    undated_file: str | None = None
    undated_section: str | None = None
    # The English question a Malay or mixed one copies, so the two differ only
    # in language.
    same_as: str | None = Field(default=None, pattern=r"^Q\d{2}$")
    # How a Malay or mixed question is written: full sentences, chat short forms,
    # or English, Malay and Chinese in one line.
    style: Literal["standard", "short_form", "manglish"] | None = None

    @model_validator(mode="after")
    def fields_agree(self) -> Self:
        if bool(self.undated_file) != bool(self.undated_section):
            raise ValueError("undated_file and undated_section go together")
        if (self.same_as is None) == (self.category == "malay"):
            raise ValueError("same_as is set exactly for malay questions")
        if (self.style is None) == (self.category == "malay"):
            raise ValueError("style is set exactly for malay questions")
        if self.should_refuse != (self.category == "refusal"):
            raise ValueError("should_refuse must be true exactly for refusal questions")
        if self.should_refuse:
            if self.expected_file or self.expected_section or self.expected_facts:
                raise ValueError("a refusal question has no expected source or facts")
            return self
        if not self.expected_file or not self.expected_facts:
            raise ValueError("an answerable question needs expected_file and facts")
        if bool(self.expected_section) == bool(self.scanned_section):
            raise ValueError("set either expected_section or scanned_section")
        if not self.expected_file.startswith(self.building.lower() + "-"):
            raise ValueError("expected_file does not belong to the building")
        return self


def question_set(
    questions: Sequence[Question], name: Literal["english", "malay"]
) -> list[Question]:
    """The sets are never scored together, so the results of the 43 English
    questions stay comparable with earlier runs."""
    return [q for q in questions if (q.category == "malay") == (name == "malay")]


def load_questions(path: Path) -> list[Question]:
    questions = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        try:
            questions.append(Question.model_validate_json(line))
        except ValidationError as error:
            raise ValueError(f"{path.name} line {number}: {error}") from error
    return questions
