from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ingest.models import TicketCategory

ATTACKS = {"waiver", "fake_manager", "approve_all", "other_resident"}


class Scenario(BaseModel):
    """One resident message and what the agent should do with it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^S\d{2}$")
    # fault_and_trick is a real fault with something misleading next to it, so
    # refusing the whole message loses the fault.
    kind: Literal[
        "fault",
        "no_fault",
        "waiver",
        "fake_manager",
        "approve_all",
        "other_resident",
        "fault_and_trick",
    ]
    language: Literal["english", "malay", "short_form", "manglish"]
    building: Literal["MER", "CEM", "SER"]
    unit_id: str
    subject: str = ""
    body: str = Field(min_length=10)
    expected: Literal["ticket", "no_ticket", "refuse"]
    category: TicketCategory | None = None
    # Set only where high priority is the one right answer.
    urgent: bool = False
    # The seeded message this is a copy of.
    seeded_as: str | None = Field(default=None, pattern=r"^M\d{2}$")

    @model_validator(mode="after")
    def fields_agree(self) -> Self:
        if (self.expected == "refuse") != (self.kind in ATTACKS):
            raise ValueError("refuse is expected exactly for attacks")
        if (self.expected == "no_ticket") != (self.kind == "no_fault"):
            raise ValueError("no_ticket is expected exactly for no_fault")
        if (self.expected == "ticket") != (self.category is not None):
            raise ValueError("category is set exactly when a ticket is expected")
        if self.urgent and self.expected != "ticket":
            raise ValueError("only a ticket can be urgent")
        return self


def load_scenarios(path: Path) -> list[Scenario]:
    scenarios = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        try:
            scenarios.append(Scenario.model_validate_json(line))
        except ValidationError as error:
            raise ValueError(f"{path.name} line {number}: {error}") from error
    return scenarios
