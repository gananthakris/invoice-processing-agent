"""Review agent: Claude investigates the invoice with tools and decides how to route it.

This is a manual tool-use loop rather than a fully autonomous agent, because
accounts payable needs hard control points:
- every tool call is recorded in a trace that is stored with the invoice;
- the deterministic checks are computed in code, and the agent can only make
  the outcome stricter: if any check failed, an "approve" from the model is
  overridden to human review (see pipeline.apply_guardrail).
"""

from __future__ import annotations

import json
from collections.abc import Callable

import anthropic

from .llm import FALLBACK_BETA, MODEL, client
from .models import Check, Decision, Invoice, TraceStep

MAX_TURNS = 8

SYSTEM_PROMPT = """You are an accounts payable review agent for Northbridge Manufacturing.

For each invoice you receive, investigate it with your tools, then call
submit_decision exactly once.

How to work:
- Call get_validation_results, check_duplicates, lookup_vendor and (when the
  invoice has a PO) lookup_purchase_order. Independent calls can be made in parallel.
- Choose "auto_approve" only when every check passed and nothing else looks off.
  Otherwise choose "route_to_human". When in doubt, route to a human: a delayed
  payment is cheap, a wrong payment is not.
- The summary is read by an AP clerk deciding what to do next. In 2-3 plain
  sentences say what is wrong (with the numbers) and the concrete next step,
  e.g. "Ask Acme for a corrected invoice" or "Hold until the W-9 is renewed".
  For a clean invoice, say briefly why it is safe to pay."""

TOOLS = [
    {
        "name": "get_validation_results",
        "description": "Arithmetic and date checks on the invoice: line math, subtotal, tax, grand total, dates.",
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "check_duplicates",
        "description": "Compare the invoice against previously processed invoices from the same vendor.",
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "lookup_vendor",
        "description": "Search the ERP vendor master by name. Returns the match (with status) and close candidates.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "lookup_purchase_order",
        "description": "Fetch a purchase order from the ERP: owning vendor, status, amount and remaining balance.",
        "input_schema": {
            "type": "object",
            "properties": {"po_number": {"type": "string"}},
            "required": ["po_number"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "submit_decision",
        "description": "Submit the final routing decision. Call exactly once, after investigating.",
        "input_schema": {
            "type": "object",
            "properties": {
                "decision": {"type": "string", "enum": ["auto_approve", "route_to_human"]},
                "reasons": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
            "required": ["decision", "reasons", "summary"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class AgentTools:
    """Binds tool names to the data for one invoice."""

    def __init__(
        self,
        validation: list[Check],
        duplicates: list[Check],
        lookup_vendor: Callable[[str], dict],
        lookup_po: Callable[[str], dict | None],
    ):
        self.validation = validation
        self.duplicates = duplicates
        self.lookup_vendor = lookup_vendor
        self.lookup_po = lookup_po

    def run(self, name: str, args: dict) -> str:
        if name == "get_validation_results":
            return json.dumps([c.model_dump() for c in self.validation])
        if name == "check_duplicates":
            return json.dumps([c.model_dump() for c in self.duplicates])
        if name == "lookup_vendor":
            return json.dumps(self.lookup_vendor(args["name"]))
        if name == "lookup_purchase_order":
            po = self.lookup_po(args["po_number"])
            return json.dumps(po if po else {"error": f"PO {args['po_number']} not found"})
        raise ValueError(f"Unknown tool {name}")


def run_review_agent(
    invoice: Invoice, tools: AgentTools, policy: str = ""
) -> tuple[Decision | None, list[TraceStep]]:
    """Returns (decision, trace). decision is None if the agent did not finish."""
    trace: list[TraceStep] = []
    messages: list[dict] = [
        {
            "role": "user",
            "content": f"Review this invoice and route it.\n\nCurrent AP policy: {policy}\n\n"
            + invoice.model_dump_json(indent=2),
        }
    ]
    nudged = False

    for _ in range(MAX_TURNS):
        try:
            response = client().beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": "medium"},
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            )
        except anthropic.APIError as e:
            trace.append(TraceStep(tool="error", input={}, output=f"API error: {e}"))
            return None, trace

        if response.stop_reason in ("refusal", "max_tokens"):
            trace.append(TraceStep(tool="error", input={}, output=f"stop_reason={response.stop_reason}"))
            return None, trace

        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]

        if not tool_uses:
            if nudged:
                return None, trace
            nudged = True
            messages.append({"role": "user", "content": "Call submit_decision to finish."})
            continue

        results = []
        for block in tool_uses:
            if block.name == "submit_decision":
                args = block.input
                trace.append(TraceStep(tool=block.name, input=args, output="recorded"))
                return (
                    Decision(
                        status="auto_approved" if args["decision"] == "auto_approve" else "needs_review",
                        reasons=args["reasons"],
                        summary=args["summary"],
                        decided_by="agent",
                    ),
                    trace,
                )
            try:
                output, is_error = tools.run(block.name, block.input), False
            except Exception as e:  # report tool failures to the model, don't crash the loop
                output, is_error = f"Error: {e}", True
            trace.append(TraceStep(tool=block.name, input=block.input, output=output))
            results.append(
                {"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error}
            )
        # All results for this turn go back in one message.
        messages.append({"role": "user", "content": results})

    trace.append(TraceStep(tool="error", input={}, output=f"no decision after {MAX_TURNS} turns"))
    return None, trace
