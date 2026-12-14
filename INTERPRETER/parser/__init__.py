"""
Parser module: Converts raw input strings into structured commands.
Supports simple text commands and structured query language.
"""
from .parser import CommandParser, ParsedCommand

__all__ = ["CommandParser", "ParsedCommand"]
