from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def stamp(value: str) -> str:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timezone required")
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FactInput(Strict):
    entity: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=300)
    quote: str = Field(min_length=1, max_length=800)
    valid_from: str
    valid_to: str | None = None

    @field_validator("valid_from", "valid_to")
    @classmethod
    def timestamp(cls, value):
        return stamp(value) if value is not None else None

    @model_validator(mode="after")
    def interval(self):
        if self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must follow valid_from")
        if self.value.casefold() not in self.quote.casefold():
            raise ValueError("value must appear in supporting quote")
        return self


class SourceInput(Strict):
    source_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    version: int = Field(ge=1)
    observed_at: str
    body: str = Field(min_length=1, max_length=20000)
    approved: bool = True
    facts: list[FactInput] = Field(max_length=50)

    @field_validator("observed_at")
    @classmethod
    def timestamp(cls, value):
        return stamp(value)

    @model_validator(mode="after")
    def source_quotes(self):
        if any(f.quote not in self.body for f in self.facts):
            raise ValueError("quote must be an exact span of source body")
        return self


class Query(Strict):
    entity: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=1, max_length=80)
    known_at: str
    effective_at: str
    provider: Literal["reference", "local"] = "reference"
    run_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")

    @field_validator("known_at", "effective_at")
    @classmethod
    def timestamp(cls, value):
        return stamp(value)


class LookupArgs(Strict):
    entity: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=1, max_length=80)


class SearchArgs(Strict):
    query: str = Field(min_length=1, max_length=160)


class Answer(Strict):
    status: Literal["answer", "review"]
    value: str | None = Field(default=None, max_length=300)
    evidence_ids: list[str] = Field(default_factory=list, max_length=10)
