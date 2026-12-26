import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .sources import load_routes

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def validate_prompt(prompt: str) -> tuple[bool, str | None]:
    words = prompt.casefold()
    names = sum(
        bool(re.search(r"\b" + r.name.lower() + r"\b", words))
        for r in load_routes().values()
    )
    if (
        not re.search(
            r"\b(states|multi[- ]state|nationwide|state.by.state|each state|every state)\b",
            words,
        )
        and names < 2
    ):
        return False, "Specify a multi-state conduct scope and differentiating columns."
    if re.search(r"\b(negligence|common law|common-law)\b", words) and not re.search(
        r"statut|codified", words
    ):
        return False, "Anchor the question to a discrete statutory rule."
    if len(words.split()) < 6:
        return False, "Specify conduct scope and differentiating columns."
    return True, None


class Locked(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ColumnSpec(Locked):
    name: Text
    question: Text
    allowed_values: Annotated[tuple[Text, ...], Field(min_length=1)]
    allow_other: bool = False
    core: bool = False
    baseline_rule: Text | None = None
    boundary_examples: tuple[Text, ...] = ()
    require_in_section: bool = False

    @property
    def buckets(self):
        extra = ("other", "not_in_section") if self.allow_other else ()
        if self.require_in_section:
            extra = (*extra, "not_in_section")
        return list(dict.fromkeys((*self.allowed_values, *extra)))


class CaptureBrief(Locked):
    prompt: Text
    topic: Text
    conduct_scope: Text
    actor: Text | None = None
    exclusions: tuple[Text, ...] = ()
    universality: Literal["universal", "patchwork"]
    lawyer_objective: Text | None = None

    @model_validator(mode="after")
    def check_capture_brief(self):
        ok, reason = validate_prompt(self.prompt)
        if not ok:
            raise ValueError(reason)
        return self


    def checkpoint_key(self) -> str:
        """Serialize brief for SQLite checkpoint identity, preserving legacy keys when new optional fields are unset."""
        data = self.model_dump()
        for opt in ("actor", "lawyer_objective", "map_column"):
            if opt in data and data[opt] is None:
                data.pop(opt)
        return json.dumps(data, separators=(",", ":"))


class ResearchBrief(CaptureBrief):
    columns: Annotated[tuple[ColumnSpec, ...], Field(min_length=1)]
    map_column: Text | None = None

    @model_validator(mode="after")
    def check_brief(self):
        names = {c.name for c in self.columns}
        if len(names) != len(self.columns):
            raise ValueError("Duplicate column names")
        if self.map_column is not None and self.map_column not in names:
            raise ValueError(f"map_column {self.map_column!r} not in columns")
        return self


def build_locked_brief(**fields):
    return ResearchBrief(**fields)


def load_brief_json(raw: str, *, allow_capture_only: bool = False):
    data = ResearchBrief.model_validate_json(raw) if not allow_capture_only else None
    if data is not None:
        return data
    import json

    parsed = json.loads(raw)
    if isinstance(parsed, dict) and "columns" in parsed:
        return ResearchBrief.model_validate(parsed)
    return CaptureBrief.model_validate(parsed)
