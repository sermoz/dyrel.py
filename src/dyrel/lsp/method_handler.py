from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from lsprotocol import types as lsp

if TYPE_CHECKING:
    from dyrel.lsp.client import LspClient


logger = logging.getLogger("dyrel.lsp")


METHOD_HANDLERS = {}


def handler(method: str):
    def decorator(handler):
        assert method not in METHOD_HANDLERS

        METHOD_HANDLERS[method] = handler
        return handler

    return decorator


@handler(lsp.INITIALIZE)
def on_initialize(cli: LspClient, params: lsp.InitializeParams) -> lsp.InitializeResult:
    # TODO: handle the case when the client is already initialized
    if params.client_info:
        cli.name = params.client_info.name

    cli.is_initialized = True

    return lsp.InitializeResult(
        server_info=lsp.ServerInfo(name="Dyrel", version="0.1"),
        capabilities=lsp.ServerCapabilities(
            position_encoding=lsp.PositionEncodingKind.Utf16,
            # position_encoding="utf-16",
        ),
    )


@handler(lsp.SHUTDOWN)
def on_shutdown(cli: LspClient, params: None) -> None:
    logger.warning("Client '%s' wants to shut down", cli.name)
    cli.is_shutdown_requested = True


def register_capabilities(client: LspClient):
    # TODO: this should belong to another module most likely
    pass
