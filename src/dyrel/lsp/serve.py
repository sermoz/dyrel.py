from __future__ import annotations

import asyncio
import json
import logging.config
import re
from dataclasses import dataclass
from typing import cast

import cattrs
import lsprotocol.converters
from lsprotocol import types as lsp

from .client import LspClient
from .exc import CloseClientConnection, LspError
from .method_handler import METHOD_HANDLERS

lsp_converter = lsprotocol.converters.get_converter()


logger = logging.getLogger("dyrel.lsp")


MAX_RPC_MESSAGE_LENGTH: int = 100 << 10


async def run_lsp_server():
    tcp_server = await asyncio.start_server(serve_client, "127.0.0.1", 17017)
    async with tcp_server:
        await tcp_server.serve_forever()


async def serve_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    logger.info("New LSP client connected!")

    cli = LspClient(reader, writer)

    while True:
        message = await extract_rpc_message(cli)

        if message is None:
            logger.info("LSP client '%s' disconnecting", cli.name or "?")
            return

        try:
            resp = await process_rpc_message(cli, message)
        except LspError as exc:
            resp = lsp.ResponseErrorMessage(
                id=cli.req_id,
                error=lsp.ResponseError(code=exc.code, message=str(exc)),
            )
        except Exception:
            logger.exception(
                "Unhandled exception while handling method '%s'", cli.req_method or "?"
            )

            resp = lsp.ResponseErrorMessage(
                id=cli.req_id,
                error=lsp.ResponseError(
                    code=lsp.ErrorCodes.InternalError,
                    message="Server-side error. Please fix Dyrel!",
                ),
            )

        if resp:
            await write_response(cli.writer, resp, method=cli.req_method)

        cli.req_id = cli.req_method = None


async def extract_rpc_message(cli: LspClient) -> bytes | None:
    headers = await read_headers(cli.reader)

    try:
        content_length = int(headers[b"Content-Length"])
    except KeyError:
        logger.warning("No 'Content-Length' header in the message")
        return None
    except ValueError:
        logger.warning(
            "Invalid 'Content-Length' header: %.500r",
            headers[b"Content-Length"],
        )
        return None

    if not 0 < content_length < MAX_RPC_MESSAGE_LENGTH:
        logger.warning("'Content-Length' is out of reasonable range: %d", content_length)
        return None

    try:
        return await cli.reader.readexactly(content_length)
    except asyncio.IncompleteReadError:
        logger.info("Client abruptly disconnected before we received the whole message")
        return None


@dataclass(eq=False, init=False, repr=False)
class GenericMessageInfo:
    """Shape of an LSP message, in its most generic form.

    This is just the 1st phase of parsing. We need to know whether this is a
    request/notification or a response. In the former case, we extract the method and
    parse it with the specific schema.
    """

    id: int | str | None = None
    method: str | None = None


async def process_rpc_message(cli: LspClient, message: bytes) -> lsp.RESPONSES | None:
    try:
        payload = json.loads(message)
    except json.JSONDecodeError as exc:
        logger.warning("Client message JSON parse error: %.500r", message, exc_info=True)
        raise LspError(
            "Could not parse the request as JSON", code=lsp.ErrorCodes.ParseError
        ) from exc

    try:
        info = cattrs.structure(payload, GenericMessageInfo)
    except Exception as exc:
        logger.warning("Malformed client input", exc_info=True)
        raise LspError("Invalid RPC message", code=lsp.ErrorCodes.InvalidRequest) from exc

    if not info.method:
        # TODO: handle client responses
        logger.error("We cannot serve client responses yet: %.500r", message)
        return

    cli.req_id = info.id
    cli.req_method = info.method

    # This is a request or notification
    logger.info("<-- #%s '%s': %r", cli.req_id or "?", cli.req_method, message)

    try:
        req_cls, resp_cls, _params_cls, _reg_opts = lsp.METHOD_TO_TYPES[cli.req_method]
    except KeyError as exc:
        logger.warning("Unrecognized LSP request method: %s", cli.req_method)
        raise LspError(
            f"Unknown method: '{cli.req_method}'", code=lsp.ErrorCodes.MethodNotFound
        ) from exc

    try:
        req = lsp_converter.structure(payload, req_cls)
    except Exception as exc:
        logger.warning("Could not parse a request/notification payload", exc_info=True)
        raise LspError(
            f"Invalid request for method '{cli.req_method}'",
            code=lsp.ErrorCodes.InvalidRequest,
        ) from exc

    if not resp_cls:
        # We currently don't handle any notifications.

        # TODO: remember to handle the case when `not cli.is_initialized`: we should
        # log and ignore this notification.
        return

    # This is a request -> needs response
    req = cast("lsp.REQUESTS", req)

    if not cli.is_initialized and req.method != lsp.INITIALIZE:
        logger.warning("Request '%s' sent before initialization", req.method)
        raise LspError("Server not initialized", code=lsp.ErrorCodes.ServerNotInitialized)

    if req.method not in METHOD_HANDLERS:
        raise LspError("Cannot handle this method")

    if cli.is_initialized and req.method == lsp.INITIALIZE:
        raise LspError("Server already initialized")

    result = METHOD_HANDLERS[req.method](cli, req.params)

    return resp_cls(id=req.id, result=result)


RE_HEADER = re.compile(rb"([^:]+?): (.+)\r\n")


async def read_headers(reader: asyncio.StreamReader) -> dict[bytes, bytes]:
    headers = {}

    while True:
        line = await reader.readline()

        if not line.endswith(b"\n"):
            # Client disconnected, possibly mid-header
            raise CloseClientConnection

        if line == b"\r\n":
            break

        mres = re.fullmatch(RE_HEADER, line)

        if mres is None:
            logger.warning("Failed to parse LSP client header: %.500r", line)
            raise CloseClientConnection

        header, value = mres.groups()
        headers[header] = value

    return headers


async def write_response(
    writer: asyncio.StreamWriter,
    resp: lsp.RESPONSES | lsp.ResponseErrorMessage,
    method: str | None = None,
):
    raw = json.dumps(lsp_converter.unstructure(resp)).encode()

    logger.info("--> #%s '%s': %r", resp.id, method or "?", raw)

    writer.write(b"Content-Length: %d\r\n\r\n" % (len(raw),))
    writer.write(raw)
    await writer.drain()


# @lsp_server.feature(lsp.TEXT_DOCUMENT_HOVER)
# def hover(ls: LanguageServer, params: lsp.HoverParams) -> lsp.Hover:
#     return lsp.Hover(
#         contents=lsp.MarkupContent(
#             kind=lsp.MarkupKind.PlainText,
#             value=f"Dyrel: {list(ls.workspace.text_documents)}",
#         )
#     )
