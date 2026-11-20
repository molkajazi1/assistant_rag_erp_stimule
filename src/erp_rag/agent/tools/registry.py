"""Tool registry: name to function, plus the LLM-facing surface track D wires in.

Every tool is a plain function `tool(store, **arguments) -> ToolResult`. For an LLM,
`tool_specs()` describes each one (name, one-line description, JSON Schema of its
arguments, the store left out), and `call_tool()` validates the arguments the model
sent, runs the tool and returns plain JSON.
"""

import inspect
from collections.abc import Callable
from functools import cache
from typing import Any, get_type_hints

from pydantic import BaseModel, ConfigDict, create_model

from erp_rag.agent.tools.aggregations import count_orders, sum_invoices, units_sold
from erp_rag.agent.tools.filters import (
    filter_invoices,
    filter_orders,
    filter_products,
    upcoming_due_invoices,
)
from erp_rag.agent.tools.joins import (
    invoice_for_order,
    latest_order,
    order_lines,
    product_buyers,
    trace_invoice,
)
from erp_rag.agent.tools.resolve import find_customers, find_products, get_records
from erp_rag.agent.tools.result import ToolResult
from erp_rag.agent.tools.store import ErpStore, default_store

Tool = Callable[..., ToolResult]

TOOLS: dict[str, Tool] = {
    tool.__name__: tool
    for tool in (
        # Lookups and name resolution
        get_records,
        find_customers,
        find_products,
        # Filters
        filter_products,
        filter_orders,
        filter_invoices,
        upcoming_due_invoices,
        # Aggregations
        count_orders,
        sum_invoices,
        units_sold,
        # Joins
        latest_order,
        order_lines,
        invoice_for_order,
        trace_invoice,
        product_buyers,
    )
}


@cache
def arguments_model(name: str) -> type[BaseModel]:
    """A Pydantic model of the tool's arguments (every parameter but the store)."""
    tool = TOOLS[name]
    hints = get_type_hints(tool)
    fields: dict[str, Any] = {
        param.name: (
            hints[param.name],
            ... if param.default is inspect.Parameter.empty else param.default,
        )
        for param in inspect.signature(tool).parameters.values()
        if param.name != "store"
    }
    return create_model(f"{name}_arguments", __config__=ConfigDict(extra="forbid"), **fields)


def describe(tool: Tool) -> str:
    return inspect.getdoc(tool).splitlines()[0]


def tool_specs() -> list[dict[str, Any]]:
    """Name, description and JSON Schema of every tool, in the shape LLM tool APIs take."""
    return [
        {
            "name": name,
            "description": describe(tool),
            "input_schema": arguments_model(name).model_json_schema(),
        }
        for name, tool in TOOLS.items()
    ]


def call_tool(
    name: str, arguments: dict[str, Any], store: ErpStore | None = None
) -> dict[str, Any]:
    """Validate an LLM's tool call, run it, and return the result as plain JSON.

    Raises KeyError for an unknown tool and pydantic.ValidationError for bad arguments,
    so the agent can report the mistake back to the model.
    """
    tool = TOOLS[name]
    validated = arguments_model(name).model_validate(arguments)
    result = tool(store or default_store(), **dict(validated))
    return result.model_dump(mode="json")
