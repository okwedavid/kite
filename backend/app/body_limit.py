import asyncio

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodyLimit:
    def __init__(self, app: ASGIApp, limit: int, timeout: float = 15):
        self.app = app
        self.limit = limit
        self.timeout = timeout

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        lengths = [value for key, value in scope["headers"] if key == b"content-length"]
        connection = (
            {"Connection": "close"} if scope.get("http_version", "1.1").startswith("1.") else {}
        )

        async def reject(code: int, detail: str) -> None:
            await JSONResponse({"detail": detail}, status_code=code, headers=connection)(
                scope, receive, send
            )

        if len(lengths) > 1 or (lengths and not lengths[0].isdigit()):
            await reject(400, "Invalid Content-Length")
            return
        if lengths:
            digits = lengths[0].lstrip(b"0") or b"0"
            if len(digits) > len(str(self.limit)) or int(digits) > self.limit:
                await reject(413, "Request body too large")
                return
        body = bytearray()
        try:
            async with asyncio.timeout(self.timeout):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > self.limit:
                        await reject(413, "Request body too large")
                        return
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            await reject(408, "Request body timed out")
            return
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
