from __future__ import annotations

import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

import lsprotocol.types as lsp

if TYPE_CHECKING:
    from dyrel.relation import Query, QueryKey, RelationFactSupport


LINE_LENGTH_UPPER_BOUND = 2**31 - 1


@dataclass(eq=True, frozen=True, slots=True)
class Pos:
    lineno: int
    column: int

    @classmethod
    def start_of_line(cls, lineno: int) -> Self:
        return cls(lineno, 0)

    @classmethod
    def end_of_line(cls, lineno: int) -> Self:
        return cls(lineno, LINE_LENGTH_UPPER_BOUND)

    def as_lsp(self) -> lsp.Position:
        return lsp.Position(self.lineno, self.column)


@dataclass(eq=True, frozen=True, slots=True)
class Range:
    start: Pos
    end: Pos

    @classmethod
    def all_line(cls, lineno) -> Self:
        return cls(Pos.start_of_line(lineno), Pos.end_of_line(lineno))

    @classmethod
    def from_frame_summary(cls, fs: traceback.FrameSummary) -> Self:
        start = Pos(
            0 if fs.lineno is None else fs.lineno - 1,
            fs.colno or 0,
        )
        end = Pos(
            start.lineno if fs.end_lineno is None else fs.end_lineno - 1,
            start.column if fs.end_colno is None else fs.end_colno,
        )
        return cls(start, end)

    def as_lsp(self) -> lsp.Range:
        return lsp.Range(self.start.as_lsp(), self.end.as_lsp())


ROOT_DIR: Path = Path("/")
FILE_BY_PATH: dict[Path, File] = {}
QUERIES_BY_FILE: dict[File, dict[QueryKey, Query]] = {}


@dataclass(eq=False, repr=False, slots=True)
class File:
    """Dyrel source file."""

    path: Path
    digest: bytes
    load_failure: LoadFailure | None
    facts: RelationFactSupport | None = None


@dataclass(eq=False, repr=False, slots=True)
class LoadFailure:
    during_compilation: bool
    message: str
    range: Range
    # The paths not necessarily all correspond to Dyrel modules.
    trace: list[ErrorTrace] | None = None

    @classmethod
    def from_syntax_error(cls, exc: SyntaxError) -> Self:
        start = Pos(
            exc.lineno - 1 if exc.lineno else 0,
            exc.offset - 1 if exc.offset else 0,
        )
        end = Pos(
            exc.end_lineno - 1 if exc.end_lineno else start.lineno,
            exc.end_offset - 1 if exc.end_offset else LINE_LENGTH_UPPER_BOUND,
        )

        return cls(
            during_compilation=True,
            message=exc.msg,
            range=Range(start, end),
        )

    @classmethod
    def from_generic_compilation_exception(cls, exc: Exception) -> Self:
        # TODO: we may need to get to the first Dyrel file frame in the traceback
        return cls(during_compilation=True, message=str(exc), range=Range.all_line(0))

    @classmethod
    def from_execution_exception(cls, exc: Exception, dyrel_filename: str) -> Self:
        stack_summary = traceback.extract_tb(exc.__traceback__)

        # Now we have to find the first frame that belongs to `file` -- that will be the
        # 'range' of our failure instance. All the previous frames are going to become
        # 'relatedInformation'.
        N = len(stack_summary) - 1

        while N >= 0 and stack_summary[N].filename != dyrel_filename:
            N -= 1

        if N < 0:
            raise RuntimeError("Exception not raised from a Dyrel module")

        return cls(
            during_compilation=False,
            message=(
                str(exc) if N == len(stack_summary) - 1 else f"[{N} frames down] {exc!s}"
            ),
            range=Range.from_frame_summary(stack_summary[N]),
            trace=[
                ErrorTrace.from_frame_summary(fs) for fs in stack_summary[N - 1 : 0 : -1]
            ],
        )


@dataclass(eq=False, repr=False, slots=True)
class ErrorTrace:
    path: Path
    range: Range
    message: str

    @classmethod
    def from_frame_summary(cls, fs: traceback.FrameSummary) -> Self:
        return cls(
            path=path_by_filename(fs.filename),
            range=Range.from_frame_summary(fs),
            message=f"in {fs.name}: {fs.line}" if fs.line else f"in {fs.name}",
        )


DYREL_PREFIX = "dyrel:"


def as_dyrel_filename(path: Path) -> str:
    assert not path.is_absolute()

    return f"{DYREL_PREFIX}{path}"


def path_by_filename(filename: str) -> Path:
    if filename.startswith(DYREL_PREFIX):
        return (ROOT_DIR / filename[len(DYREL_PREFIX) :]).absolute()
    else:
        return Path(filename)
