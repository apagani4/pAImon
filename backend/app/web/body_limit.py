"""Límite de cuerpo antes de validar o hashear entradas de autenticación."""
from fastapi.responses import JSONResponse


class AuthBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope.get("method") != "POST"
                or scope.get("path") not in {"/demo/login", "/demo/account/login", "/demo/register"}):
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            part = message.get("body", b"")
            if len(body) + len(part) > 8192:
                response = JSONResponse({"detail": "Solicitud demasiado grande"}, status_code=413,
                                        headers={"Cache-Control": "no-store"})
                return await response(scope, receive, send)
            body.extend(part)
            if not message.get("more_body", False):
                break
        sent = False
        async def limited_receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, limited_receive, send)
