"""The one result shape every tool returns: matching records plus what to cite."""

from collections.abc import Iterable
from decimal import Decimal

from pydantic import BaseModel, Field, computed_field

from erp_rag.ingestion.chunking import Record


class ToolResult(BaseModel):
    records: list[Record] = Field(description="The records the tool matched.")
    related: list[Record] = Field(
        default_factory=list,
        description="Records reached through a join (an order's customer, a line's product).",
    )
    count: int = Field(description="Number of matched records.")
    total: Decimal | int | None = Field(
        default=None, description="Sum computed by an aggregation tool (money or units)."
    )
    counts_by_status: dict[str, int] | None = Field(
        default=None, description="Matched records per status, for count tools."
    )

    @computed_field
    @property
    def source_ids(self) -> list[str]:
        """Every record ID the answer rests on, for citations."""
        return unique_ids([*self.records, *self.related])


def unique(records: Iterable[Record]) -> list[Record]:
    """Drop repeated records (the same customer of several orders), keeping first-seen order."""
    seen: dict[str, Record] = {}
    for record in records:
        seen.setdefault(record.id, record)
    return list(seen.values())


def unique_ids(records: Iterable[Record]) -> list[str]:
    return [record.id for record in unique(records)]


def matched(records: list, related: Iterable[Record] = (), **aggregates) -> ToolResult:
    return ToolResult(records=records, related=unique(related), count=len(records), **aggregates)
