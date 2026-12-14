from __future__ import annotations

import logging
from collections.abc import Collection
from pathlib import Path
from typing import TYPE_CHECKING

import lsprotocol.types as lsp

from dyrel.host.source import FILE_BY_PATH

if TYPE_CHECKING:
    from dyrel.lsp.client import LspClient

logger = logging.getLogger("dyrel.lsp")


def publish_diagnostics(cli: LspClient, files: Collection[Path] | None = None):
    from dyrel.host.source import ROOT_DIR

    for file in (
        FILE_BY_PATH.values() if files is None else (FILE_BY_PATH[file] for file in files)
    ):
        if file.compilation_failure is None:
            diagnostics = []
        else:
            diagnostics = [
                lsp.Diagnostic(
                    range=lsp.Range(
                        start=lsp.Position(
                            line=file.compilation_failure.start_lineno,
                            character=file.compilation_failure.start_offset,
                        ),
                        end=lsp.Position(
                            line=file.compilation_failure.end_lineno,
                            character=file.compilation_failure.end_offset,
                        ),
                    ),
                    message=file.compilation_failure.message,
                    severity=lsp.DiagnosticSeverity.Error,
                    source="Dyrel engine",
                )
            ]

        notification = lsp.PublishDiagnosticsNotification(
            params=lsp.PublishDiagnosticsParams(
                uri=(ROOT_DIR / file.path).absolute().as_uri(),
                diagnostics=diagnostics,
            ),
        )

        cli.write_message(notification)

    logger.info(
        "'%s': sent diagnostics for %d files",
        cli.name or "?",
        len(files) if files is not None else len(FILE_BY_PATH),
    )
