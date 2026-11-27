"""Chat API errors."""

from __future__ import annotations


class ChatAPIError(Exception):
    """Base error for chat API integration."""


class ChatAPIAuthError(ChatAPIError):
    """401/403 - invalid client credentials or org/user access."""


class ChatAPINetworkError(ChatAPIError):
    """Connection, timeout, or transport failure."""


class ChatAPIResponseError(ChatAPIError):
    """Non-success HTTP status or malformed JSON body."""
