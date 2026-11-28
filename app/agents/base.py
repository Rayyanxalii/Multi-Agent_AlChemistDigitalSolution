"""Shared pieces for all agents."""

from dataclasses import dataclass
from typing import Generic, TypeVar

from app.llm import Usage

T = TypeVar("T")


@dataclass
class AgentResult(Generic[T]):
    """What every agent returns: its validated output plus telemetry."""

    output: T
    usage: Usage
