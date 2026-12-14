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

LSP_CLIENTS: set[LspClient] = set()


async def run_lsp_server():
    tcp_server = await asyncio.start_server(serve_client, "127.0.0.1", 17017)
    async with tcp_server:
        await tcp_server.serve_forever()


async def serve_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    logger.info("New LSP client connected!")

    cli = LspClient(reader, writer)
    LSP_CLIENTS.add(cli)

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

        LSP_CLIENTS.remove(cli)

        writer.close()
        await writer.wait_closed()


async def _serve_client(cli: LspClient):
    while not cli.should_stop:
        await cli.drain()

        msg_bytes = await extract_message(cli)

        if msg_bytes is None:
            return

        try:
            msg_json = json.loads(msg_bytes)
        except json.JSONDecodeError:
            logger.warning("Client message JSON parse error", exc_info=True)
            cli.write_message(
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

            case InvalidReplyableMessage(id, message):
                logger.warning("Invalid RPC message: %s", message)
                cli.write_message(
                    lsp.ResponseErrorMessage(
                        id=id,
                        error=lsp.ResponseError(
                            code=lsp.ErrorCodes.InvalidRequest,
                            message=message,
                        ),
                    )
                )

            case ResponseMessage(id):
                logger.info("<-- %s #%s", "RES" if "result" in msg_json else "ERR", id)
                process_response(cli, msg_json, id)

            case RequestMessage(id, method):
                if id is not None:
                    logger.info("<-- REQ #%s '%s'", id, method)
                else:
                    logger.info("<-- NOT '%s'", method)

                resp = process_request(cli, msg_json, id, method)
                if resp:
                    cli.write_message(resp, req_method=method)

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


def process_request(
    cli: LspClient, msg_json, req_id: int | str | None, method: str
) -> lsp.RESPONSES | lsp.ResponseErrorMessage | None:
    """Process 'msg_json' which is assumed to be either request or notification.

    :param req_id, method: what we already got from envelope parsing.
    :return: Response only when this is request rather than notification.
    """
    try:
        return _process_request(cli, msg_json, method)
    except LspError as exc:
        is_request = method_is_request(method)

        logger.log(
            logging.INFO if is_request else logging.WARNING,
            "LSP error while processing '%s'",
            method,
            exc_info=not is_request,
        )

        if is_request:
            return lsp.ResponseErrorMessage(
                id=req_id,
                error=lsp.ResponseError(
                    code=exc.code,
                    message=str(exc),
                ),
            )
    except Exception:
        logger.exception("Exception while processing '%s'", method)

        if method_is_request(method):
            return lsp.ResponseErrorMessage(
                id=req_id,
                error=lsp.ResponseError(
                    code=lsp.ErrorCodes.InternalError,
                    message="Server-side error. Please fix Dyrel!",
                ),
            )


def method_is_request(method: str) -> bool:
    """Is the given method a request as opposed to notification?

    NOTE: for unrecognized methods, we consider them requests as they need a response.
    """
    if method not in lsp.METHOD_TO_TYPES:
        return True

    _req_cls, resp_cls, _params_cls, _reg_opts = lsp.METHOD_TO_TYPES[method]
    return resp_cls is not None


def _process_request(cli: LspClient, msg_json, method: str) -> lsp.RESPONSES | None:
    try:
        req_cls, resp_cls, _params_cls, _reg_opts = lsp.METHOD_TO_TYPES[method]
    except KeyError as exc:
        raise LspError(
            f"Unrecognized LSP method: '{method}'", code=lsp.ErrorCodes.MethodNotFound
        ) from exc

    try:
        msg = lsp_converter.structure(msg_json, req_cls)
    except Exception as exc:
        raise LspError(
            f"Request does not conform to the provided method '{method}'",
            code=lsp.ErrorCodes.InvalidRequest,
        ) from exc

    if not cli.is_initialized and method != (lsp.INITIALIZE if resp_cls else lsp.EXIT):
        raise LspError("Server not initialized", code=lsp.ErrorCodes.ServerNotInitialized)

    if msg.method not in METHOD_HANDLERS:
        raise LspError("Cannot handle this method", code=lsp.ErrorCodes.MethodNotFound)

    if resp_cls:
        msg = cast("lsp.REQUESTS", msg)
        result = METHOD_HANDLERS[msg.method](cli, msg.params)
        return resp_cls(id=msg.id, result=result)
    else:
        METHOD_HANDLERS[msg.method](cli, msg.params)
        return None


def process_response(cli: LspClient, msg_json, resp_id: int):
    if resp_id not in cli.server_requests:
        logger.info("Unexpected client response #%d", resp_id)
        return

    req = cli.server_requests[resp_id]

    try:
        resp = lsp_converter.structure(msg_json, req.resp_cls)
    except Exception as exc:
        logger.exception(
            "Failed to structure the server response with schema '%s'",
            req.resp_cls.__name__,
        )
        req.future.set_exception(exc)
    else:
        req.future.set_result(resp.result)
