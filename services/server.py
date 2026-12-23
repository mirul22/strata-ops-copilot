"""Starts a service on this computer. Used by the API and the property API."""

import socket

import uvicorn
from fastapi import FastAPI

HOST = "127.0.0.1"


def port_in_use(port: int) -> bool:
    """Asks by connecting. On Windows, starting can succeed even when another program
    has the port, and that program could then answer instead."""
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, port)) == 0


def serve(app: FastAPI, port: int) -> None:
    if port_in_use(port):
        raise SystemExit(
            f"Port {port} is already used by another program. Choose another one, "
            f"for example --port {port + 1}."
        )
    uvicorn.run(app, host=HOST, port=port)
