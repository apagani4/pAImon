"""Pruebas de disponibilidad básica, sin servicios externos."""

import asyncio
import socket

import httpx
from fastapi import FastAPI


def test_app_can_be_imported():
    from app.main import app

    assert isinstance(app, FastAPI)


def test_health_without_external_connections(monkeypatch):
    original_connect = socket.socket.connect

    def reject_connection(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("La comprobación de salud no debe abrir conexiones de red")
        return original_connect(sock, address)

    from app.main import app

    async def request_health():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/health")

    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", reject_connection)
        response = asyncio.run(request_health())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
