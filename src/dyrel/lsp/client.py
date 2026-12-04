from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass(eq=False, repr=False, init=True, slots=True)
class LspClient:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    name: str | None = None
    next_req_id: int = 1
    pending_requests: dict = field(default_factory=dict)

    # Method and ID of the client request being handled now. Used mostly for debugging
    # purposes. Extracted as soon as possible, even if the whole schema is broken.
    req_id: str | int | None = None
    req_method: str | None = None

    @property
    def is_initialized(self) -> bool:
        return self.name is not None
