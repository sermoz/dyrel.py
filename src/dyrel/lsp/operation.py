from __future__ import annotations

import logging
from collections.abc import Collection
from pathlib import Path
from typing import TYPE_CHECKING

import lsprotocol.types as lsp

import dyrel.host.source as src

if TYPE_CHECKING:
    from dyrel.lsp.client import LspClient

logger = logging.getLogger("dyrel.lsp")


def publish_diagnostics(cli: LspClient, files: Collection[Path] | None = None):
    for file in (
        src.FILE_BY_PATH.values()
        if files is None
        else (src.FILE_BY_PATH[file] for file in files)
    ):
        diagnostics = []

        if file.load_failure:
            diagnostics.append(
                lsp.Diagnostic(
                    range=file.load_failure.range.as_lsp(),
                    message=file.load_failure.message,
                    severity=lsp.DiagnosticSeverity.Error,
                    source="Dyrel",
                    related_information=[
                        lsp.DiagnosticRelatedInformation(
                            message=errtrace.message,
                            location=lsp.Location(
                                uri=errtrace.path.as_uri(),
                                range=errtrace.range.as_lsp(),
                            ),
                        )
                        for errtrace in file.load_failure.trace or ()
                    ],
                )
            )

        notification = lsp.PublishDiagnosticsNotification(
            params=lsp.PublishDiagnosticsParams(
                uri=(src.ROOT_DIR / file.path).absolute().as_uri(),
                diagnostics=diagnostics,
            ),
        )

        cli.write_message(notification)

    logger.info(
        "'%s': sent diagnostics for %d files",
        cli.name or "?",
        len(files) if files is not None else len(src.FILE_BY_PATH),
    )
