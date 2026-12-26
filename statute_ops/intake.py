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


class ResearchBrief(Locked):
    prompt: Text
    topic: Text
    conduct_scope: Text
    exclusions: tuple[Text, ...]
    universality: Literal["universal", "patchwork"]
    columns: Annotated[tuple[ColumnSpec, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def check_brief(self):
        ok, reason = validate_prompt(self.prompt)
        if not ok:
            raise ValueError(reason)
        if len({c.name for c in self.columns}) != len(self.columns):
            raise ValueError("Duplicate column names")
        return self


def build_locked_brief(**fields):
    return ResearchBrief(**fields)
