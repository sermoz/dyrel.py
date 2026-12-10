from __future__ import annotations

import enum
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from dyrel.relation import Query, QueryKey, RelationFactSupport


ROOT_DIR: Path
FILE_BY_PATH: dict[Path, SourceFile] = {}
QUERIES_BY_FILE: dict[SourceFile, dict[QueryKey, Query]] = {}

LINE_LENGTH_UPPER_BOUND = 2**31 - 1


@dataclass(eq=False, repr=False, slots=True)
class SourceFile:
    path: Path
    digest: bytes
    state: SourceFileState
    compilation_failure: CompilationFailure | None = None
    facts: RelationFactSupport | None = None


@dataclass(eq=False, repr=False, slots=True)
class CompilationFailure:
    message: str
    start_lineno: int
    start_offset: int
    end_lineno: int
    end_offset: int

    @classmethod
    def from_syntax_error(cls, exc: SyntaxError) -> Self:
        start_lineno: int = exc.lineno - 1 if exc.lineno else 0
        start_offset: int = exc.offset - 1 if exc.offset else 0
        end_lineno: int = exc.end_lineno - 1 if exc.end_lineno else start_lineno
        end_offset: int = (
            exc.end_offset - 1 if exc.end_offset else LINE_LENGTH_UPPER_BOUND
        )

        return cls(
            message=exc.msg,
            start_lineno=start_lineno,
            start_offset=start_offset,
            end_lineno=end_lineno,
            end_offset=end_offset,
        )


class SourceFileState(enum.Enum):
    FAILED_TO_COMPILE = enum.auto()
    FAILED_TO_RUN = enum.auto()
    OK = enum.auto()
