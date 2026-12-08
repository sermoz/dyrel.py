from __future__ import annotations

import asyncio
import json
import logging.config
import re
import sys
from dataclasses import dataclass
from typing import Any, TypeAlias, assert_never, cast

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

    try:
        await _serve_client(cli)
    except CloseClientConnection:
        pass
    except Exception:
        logger.exception(
            "Unhandled exception for client '%s', disconnecting", cli.name or "?"
        )
    finally:
        logger.info("Disconnecting from '%s'", cli.name)

        writer.close()
        await writer.wait_closed()


async def _serve_client(cli: LspClient):
    while not cli.is_shutdown_requested:
        msg_bytes = await extract_message(cli)

        if msg_bytes is None:
            return

        try:
            msg_json = json.loads(msg_bytes)
        except json.JSONDecodeError:
            logger.warning("Client message JSON parse error", exc_info=True)
            await cli.write_message(
                lsp.ResponseErrorMessage(
                    error=lsp.ResponseError(
                        code=lsp.ErrorCodes.ParseError,
                        message="Could not parse the message as JSON",
                    )
                )
            )
            continue

        logger.debug("       <- %s", msg_json)

        envelope = parse_envelope(msg_json)

        match envelope:
            case InvalidNonreplyableMessage(message):
                logger.warning(
                    "Invalid RPC message (no response to send back): %s", message
                )
                continue

            case InvalidReplyableMessage(id, message):
                logger.warning("Invalid RPC message: %s", message)
                await cli.write_message(
                    lsp.ResponseErrorMessage(
                        id=id,
                        error=lsp.ResponseError(
                            code=lsp.ErrorCodes.InvalidRequest,
                            message=message,
                        ),
                    )
                )
                continue

            case ResponseMessage(id):
                logger.info("<-- %s #%s", "RES" if "result" in msg_json else "ERR", id)
                logger.error("Got a response from the client, we don't handle them yet")
                continue

            case RequestMessage(id, method):
                if id is not None:
                    logger.info("<-- REQ #%s '%s'", id, method)
                else:
                    logger.info("<-- NOT '%s'", method)

                await process_request(cli, msg_json, id, method)

            case _:
                assert_never(envelope)


async def extract_message(cli: LspClient) -> bytes:
    headers = await read_headers(cli.reader)

    try:
        content_length = int(headers[b"Content-Length"])
    except KeyError:
        logger.warning("No 'Content-Length' header in the message")
        raise CloseClientConnection from sys.exception()
    except ValueError:
        logger.warning(
            "Invalid 'Content-Length' header: %r",
            headers[b"Content-Length"],
        )
        raise CloseClientConnection from sys.exception()

    if not 0 < content_length < MAX_RPC_MESSAGE_LENGTH:
        logger.warning("'Content-Length' is out of reasonable range: %d", content_length)
        raise CloseClientConnection

    try:
        return await cli.reader.readexactly(content_length)
    except asyncio.IncompleteReadError:
        logger.info("Client abruptly disconnected before we received the whole message")
        raise CloseClientConnection from sys.exception()


RE_HEADER = re.compile(rb"([^:]+?): (.+)\r\n")


async def read_headers(reader: asyncio.StreamReader) -> dict[bytes, bytes]:
    headers = {}

    while True:
        line = await reader.readline()

        if not line.endswith(b"\n"):
            logger.warning("Client disconnected mid-header: %r", line)
            raise CloseClientConnection

        if line == b"\r\n":
            break

        mres = re.fullmatch(RE_HEADER, line)

        if mres is None:
            logger.warning("Failed to parse RPC message header: %r", line)
            raise CloseClientConnection

        header, value = mres.groups()
        headers[header] = value

    return headers


@dataclass(frozen=True, slots=True)
class RequestMessage:
    id: str | int | None
    method: str


@dataclass(frozen=True, slots=True)
class ResponseMessage:
    id: int  # this id is always ours, so it's an integer


@dataclass(frozen=True, slots=True)
class InvalidReplyableMessage:
    id: int | str | None
    message: str


@dataclass(frozen=True, slots=True)
class InvalidNonreplyableMessage:
    message: str


MessageEnvelope: TypeAlias = (
    RequestMessage
    | ResponseMessage
    | InvalidReplyableMessage
    | InvalidNonreplyableMessage
)


def parse_envelope(msg: Any) -> MessageEnvelope:
    if not isinstance(msg, dict):
        return InvalidReplyableMessage(id=None, message="Message is not a JSON object")

    if "id" in msg:
        responsish = "method" not in msg and ("result" in msg or "error" in msg)

        if responsish:
            # bool is also an int, therefore no `isinstance`.
            if type(msg["id"]) is int:
                return ResponseMessage(id=msg["id"])
            else:
                return InvalidNonreplyableMessage(
                    f"Invalid message ID: got '{type(msg['id']).__name__}', expected int"
                )
        elif not isinstance(msg["id"], (str, int)):
            return InvalidReplyableMessage(
                id=None,
                message=f"Invalid message ID: got '{type(msg['id']).__name__}', expected int or str",
            )
        elif not ("method" in msg and isinstance(msg["method"], str)):
            return InvalidReplyableMessage(
                id=msg["id"],
                message="Method is missing or invalid",
            )
        else:
            return RequestMessage(
                id=msg["id"],
                method=msg["method"],
            )
    elif "method" in msg:
        if isinstance(msg["method"], str):
            return RequestMessage(id=None, method=msg["method"])
        else:
            return InvalidNonreplyableMessage("Method is missing or invalid")
    else:
        return InvalidReplyableMessage(id=None, message="Invalid message")


async def process_request(
    cli: LspClient, msg_json, req_id: int | str | None, method: str
):
    """Process 'msg_json' which is assumed to be either request or notification.

    :param req_id, method: what we already got from envelope parsing.
    """
    resp = None

    try:
        resp = await _process_request(cli, msg_json, req_id, method)
    except LspError as exc:
        logger.warning("Got LSP exception while handling '%s'", method, exc_info=True)

        if req_id is not None:
            resp = lsp.ResponseErrorMessage(
                id=req_id,
                error=lsp.ResponseError(
                    code=exc.code,
                    message=str(exc),
                ),
            )
    except Exception:
        logger.exception("Got unhandled exception while handling '%s'", method)

        if req_id is not None:
            resp = lsp.ResponseErrorMessage(
                id=req_id,
                error=lsp.ResponseError(
                    code=lsp.ErrorCodes.InternalError,
                    message="Server-side error. Please fix Dyrel!",
                ),
            )

    if resp:
        await cli.write_message(resp, req_method=method)


async def _process_request(
    cli: LspClient,
    msg_json,
    req_id: int | str | None,
    method: str,
) -> lsp.RESPONSES | None:
    try:
        req_cls, resp_cls, _params_cls, _reg_opts = lsp.METHOD_TO_TYPES[method]
    except KeyError as exc:
        raise LspError(
            f"Unrecognized LSP method: '{method}'", code=lsp.ErrorCodes.MethodNotFound
        ) from exc

    try:
        req = lsp_converter.structure(msg_json, req_cls)
    except Exception as exc:
        raise LspError(
            f"Request does not conform to the provided method '{method}'",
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

    if cli.is_initialized and req.method == lsp.INITIALIZE:
        raise LspError("Server already initialized")

    if req.method not in METHOD_HANDLERS:
        raise LspError("Cannot handle this method", code=lsp.ErrorCodes.MethodNotFound)

    result = METHOD_HANDLERS[req.method](cli, req.params)

    return resp_cls(id=req.id, result=result)


# @lsp_server.feature(lsp.TEXT_DOCUMENT_HOVER)
# def hover(ls: LanguageServer, params: lsp.HoverParams) -> lsp.Hover:
#     return lsp.Hover(
#         contents=lsp.MarkupContent(
#             kind=lsp.MarkupKind.PlainText,
#             value=f"Dyrel: {list(ls.workspace.text_documents)}",
#         )
#     )
