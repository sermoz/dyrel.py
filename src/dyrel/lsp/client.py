from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field

import lsprotocol.converters

lsp_converter = lsprotocol.converters.get_converter()

logger = logging.getLogger("dyrel.lsp")


@dataclass(eq=False, repr=False, init=True, slots=True)
class LspClient:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    is_initialized: bool = False
    is_shutdown_requested: bool = False
    name: str = "<uninitialized>"
    next_req_id: int = 1
    pending_requests: dict = field(default_factory=dict)

    async def write_message(self, msg, req_method=None):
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
        await self.writer.drain()
