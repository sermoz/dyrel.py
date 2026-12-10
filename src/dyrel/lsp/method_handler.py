from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import lsprotocol.types as lsp

import dyrel.lsp.operation as op
from dyrel.lsp.client import DynamicRegistrationSupport
from dyrel.lsp.exc import LspError

if TYPE_CHECKING:
    from dyrel.lsp.client import LspClient


logger = logging.getLogger("dyrel.lsp")


METHOD_HANDLERS = {}


def handler_for(method: str):
    def decorator(handler):
        assert method not in METHOD_HANDLERS

        METHOD_HANDLERS[method] = handler
        return handler

    return decorator


@handler_for(lsp.SHUTDOWN)
def on_shutdown(cli: LspClient, _params: None) -> None:
    logger.info("Client '%s' wants to shut down", cli.name)


@handler_for(lsp.EXIT)
def on_exit(cli: LspClient, _params: None):
    cli.should_stop = True


@handler_for(lsp.SET_TRACE)
def on_set_trace(_cli: LspClient, _params: lsp.SetTraceParams):
    logger.info("$/setTrace: ignore")


@handler_for(lsp.INITIALIZE)
def on_initialize(cli: LspClient, params: lsp.InitializeParams) -> lsp.InitializeResult:
    if cli.is_initialized:
        raise LspError("Server already initialized")

    text_document_caps = params.capabilities.text_document

    if (
        text_document_caps
        and text_document_caps.hover
        and text_document_caps.hover.dynamic_registration is True
    ):
        cli.dynamic_reg |= DynamicRegistrationSupport.Hover

    if params.client_info:
        cli.name = params.client_info.name

    cli.is_initialized = True

    return lsp.InitializeResult(
        server_info=lsp.ServerInfo(name="Dyrel", version="0.1"),
        capabilities=lsp.ServerCapabilities(
            position_encoding=lsp.PositionEncodingKind.Utf16,
        ),
    )


@handler_for(lsp.INITIALIZED)
def on_initialized(cli: LspClient, _params: lsp.InitializedParams):
    from dyrel.host.source import ROOT_DIR

    if DynamicRegistrationSupport.Hover in cli.dynamic_reg:

        @cli.schedule()
        async def register_hover_capability():
            logger.info("Registering for dynamic hover..")
            result: None = await cli.send_request(
                req_cls=lsp.RegistrationRequest,
                resp_cls=lsp.RegistrationResponse,
                params=lsp.RegistrationParams(
                    registrations=[
                        lsp.Registration(
                            id="hover",
                            method=lsp.TEXT_DOCUMENT_HOVER,
                            register_options=lsp.HoverRegistrationOptions(
                                document_selector=[
                                    lsp.TextDocumentFilterPattern(
                                        pattern=(ROOT_DIR / "*.py").absolute().as_posix(),
                                        language="python",
                                        scheme="file",
                                    )
                                ]
                            ),
                        )
                    ]
                ),
            )
            assert result is None
            logger.info("Registered for dynamic hover!")

    # TODO: improve this?
    cli.schedule(cli)(op.publish_diagnostics)


@handler_for(lsp.TEXT_DOCUMENT_HOVER)
def on_hover(_cli: LspClient, params: lsp.HoverParams) -> lsp.HoverResult:
    return lsp.Hover(
        contents=lsp.MarkupContent(
            kind=lsp.MarkupKind.PlainText,
            value=f"You are at {params.position.line}, {params.position.character}",
        )
    )
