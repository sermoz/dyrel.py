from __future__ import annotations

import lsprotocol.types as lsp


class CloseClientConnection(Exception):
    """Helper exception class: raise to close connection with this LSP client.

    Supposed to be used in unrecoverable error situations.
    """


class LspError(Exception):
    code = lsp.LSPErrorCodes.RequestFailed

    def __init__(self, message, code=None):
        super().__init__(message)

        if code is not None:
            self.code = code
