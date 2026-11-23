"""Request identity captured synchronously when starting a recorded operation."""

from contextvars import ContextVar

current_actor = ContextVar("declarack_actor", default=None)
