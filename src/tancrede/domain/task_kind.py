"""Kinds of model tasks, used for routing (SPEC §6)."""

from enum import StrEnum


class TaskKind(StrEnum):
    AGENT = "agent"
    ANSWER = "answer"
    CHAT = "chat"
    SUMMARIZE = "summarize"
    EXTRACT = "extract"
    CLASSIFY_TOPIC = "classify_topic"
    TAG = "tag"
