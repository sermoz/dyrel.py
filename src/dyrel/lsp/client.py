from __future__ import annotations

import asyncio
import enum
import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import lsprotocol.converters

from dyrel import util

if TYPE_CHECKING:
    import lsprotocol.types as lsp

lsp_converter = lsprotocol.converters.get_converter()

logger = logging.getLogger("dyrel.lsp")


class DynamicRegistrationSupport(enum.Flag):
    Nothing = 0

    Hover = enum.auto()


@dataclass(eq=False, repr=False, init=True, slots=True)
class LspClient:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    name: str = "(unknown client)"
    is_initialized: bool = False
    dynamic_reg: DynamicRegistrationSupport = DynamicRegistrationSupport.Nothing

    should_stop: bool = False
    tasks: set[asyncio.Task] = field(default_factory=set)
    next_req_id: int = 1
    server_requests: dict[int, ServerRequest] = field(default_factory=dict)

    def _allocate_request_id(self) -> int:
        req_id = self.next_req_id
        self.next_req_id += 1
        return req_id

    def drain(self):
        return self.writer.drain()

    def write_message(self, msg, req_method=None) -> None:
        msg_json = lsp_converter.unstructure(msg)
        msg_bytes = json.dumps(msg_json).encode()

        if "id" not in msg_json:
            logger.info("--> NOT '%s'", msg_json["method"])
        elif "method" in msg_json:
            logger.info("--> REQ #%s '%s'", msg_json["id"], msg_json["method"])
        else:
            logger.info(
                "--> %s #%s '%s'",
                "RES" if "result" in msg_json else "ERR",
                msg_json["id"],
                req_method or "?",
            )

        logger.debug("       -> %s", msg_json)

        self.writer.write(b"Content-Length: %d\r\n\r\n" % (len(msg_bytes),))
        self.writer.write(msg_bytes)

    def schedule(
        self, func: Callable | None = None, /, task_name: str | None = None, **params
    ):
        def do_schedule(func):
            assert inspect.iscoroutinefunction(func)

            task = asyncio.create_task(
                func(self, **params), name=task_name or util.guess_callable_name(func)
            )
            self.tasks.add(task)
            task.add_done_callback(self._on_done)

        if func is None:
            return do_schedule

        do_schedule(func)

    def _on_done(self, task: asyncio.Task):
        self.tasks.remove(task)

        if task.cancelled():
            return

        if task.exception() is not None:
            logger.error(
                "Unhandled exception in async handler '%s'",
                task.get_name(),
                exc_info=task.exception(),
            )

    async def send_request(
        self, req_cls: type[lsp.REQUESTS], resp_cls: type[lsp.RESPONSES], params: Any
    ) -> Any:
        req_id = self._allocate_request_id()

        # The future is resolved with the "result" key of the response. In case the
        # response has "error", we raise an exception with the error message and code.
        future = asyncio.get_running_loop().create_future()
        self.server_requests[req_id] = ServerRequest(future, resp_cls)

        req = req_cls(id=req_id, params=params)
        self.write_message(req)

        try:
            return await asyncio.wait_for(future, timeout=10)
        except TimeoutError:
            logger.warning("Request '%s' timed out, cancelled", req.method)
            raise
        finally:
            self.server_requests.pop(req_id)


@dataclass(eq=False, repr=False, slots=True)
class ServerRequest:
    future: asyncio.Future
    resp_cls: type[lsp.RESPONSES]


def schedule_for_all_lsp_clients(
    func: Callable | None = None, /, task_name: str | None = None, **params
):
    def do_schedule(func):
        from dyrel.lsp.serve import LSP_CLIENTS

        for cli in LSP_CLIENTS:
            cli.schedule(func, task_name=task_name, **params)

    if func is None:
        return do_schedule

    do_schedule(func)
