"""Tool registry: one decorator turns a Python function into a tool the model
can call, with a JSON schema, a risk tier and argument validation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .safety import Risk


class ToolError(Exception):
    """A failure the model should hear about in plain words."""


@dataclass
class Param:
    type: str                      # string | integer | number | boolean
    description: str
    enum: list[str] | None = None


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., str]
    params: dict[str, Param] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    risk: Risk = Risk.SAFE
    untrusted: bool | Callable[[dict], bool] = False   # output comes from outside
    risk_for: Callable[[dict], Risk] | None = None   # risk that depends on args
    describe: Callable[[dict], str] | None = None    # sentence for confirmation

    def schema(self) -> dict:
        props = {}
        for k, p in self.params.items():
            d: dict[str, Any] = {"type": p.type, "description": p.description}
            if p.enum:
                d["enum"] = p.enum
            props[k] = d
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": props, "required": self.required}}}

    def effective_risk(self, args: dict) -> Risk:
        """Per-action risk when the tool defines it (recall is safer than
        forget), otherwise the tool's own tier."""
        return Risk(self.risk_for(args) if self.risk_for else self.risk)

    def is_untrusted(self, args: dict) -> bool:
        return bool(self.untrusted(args) if callable(self.untrusted) else self.untrusted)

    def summary(self, args: dict) -> str:
        if self.describe:
            try:
                return self.describe(args)
            except Exception:
                pass
        shown = ", ".join(f"{k}={v!r}" for k, v in args.items())
        return f"{self.name.replace('_', ' ')}({shown})"

    def validate(self, args: Any) -> dict:
        """Coerce the model's arguments to the declared types; reject the rest."""
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolError("arguments must be an object")
        out = {}
        for k, v in args.items():
            p = self.params.get(k)
            if p is None or v is None:
                continue                                    # unknown keys are dropped
            try:
                if p.type == "integer":
                    v = int(float(v))
                elif p.type == "number":
                    v = float(v)
                elif p.type == "boolean":
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes")
                else:
                    v = str(v).strip()
            except (TypeError, ValueError):
                raise ToolError(f"{k} should be a {p.type}")
            if p.enum and v not in p.enum:
                raise ToolError(f"{k} must be one of: {', '.join(p.enum)}")
            out[k] = v
        missing = [k for k in self.required if out.get(k) in (None, "")]
        if missing:
            raise ToolError(f"missing {', '.join(missing)}")
        return out


class Registry:
    def __init__(self) -> None:
        self.tools: dict[str, Tool] = {}

    def add(self, t: Tool) -> Tool:
        if t.name in self.tools:
            raise ValueError(f"duplicate tool {t.name}")
        self.tools[t.name] = t
        return t

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    def __len__(self) -> int:
        return len(self.tools)

    def __iter__(self):
        return iter(self.tools.values())


REGISTRY = Registry()


def tool(name: str, description: str, *, params: dict[str, Param] | None = None,
         required: list[str] | None = None, risk: Risk = Risk.SAFE, untrusted=False,
         risk_for=None, describe=None, registry: Registry | None = None):
    def deco(fn):
        (registry if registry is not None else REGISTRY).add(Tool(name, description, fn, params or {}, required or [],
                                        risk, untrusted, risk_for, describe))
        return fn
    return deco


def S(desc: str, enum: list[str] | None = None) -> Param:
    return Param("string", desc, enum)


def N(desc: str) -> Param:
    return Param("number", desc)
