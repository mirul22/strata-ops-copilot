import argparse
import os
import socket

import uvicorn
from dotenv import load_dotenv

from agent.store import role_of
from rag.store import connect
from services.api.app import create_app
from services.api.tokens import User, check_secret, make_token

HOST = "127.0.0.1"


def print_token(user_id: str) -> None:
    secret = check_secret(os.environ.get("API_TOKEN_SECRET"))
    with connect() as conn:
        role = role_of(conn, user_id)
    if role is None:
        raise SystemExit(f"There is no user {user_id}")
    user = User.model_validate({"user_id": user_id, "role": role})
    print(make_token(user, secret))


def port_in_use(port: int) -> bool:
    """Asks by connecting. On Windows, starting can succeed even when another program
    has the port, and that program could then answer instead."""
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, port)) == 0


def serve(port: int) -> None:
    app = create_app()
    if port_in_use(port):
        raise SystemExit(
            f"Port {port} is already used by another program. Choose another one, "
            "for example --port 8011."
        )
    uvicorn.run(app, host=HOST, port=port)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m services.api")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_command = commands.add_parser(
        "serve", help="run the API, on this computer only"
    )
    serve_command.add_argument("--port", type=int, default=8010)
    token = commands.add_parser("token", help="print a token that lasts 15 minutes")
    token.add_argument("user", help="a seeded user id, such as MGR01")
    args = parser.parse_args(argv)
    if args.command == "token":
        print_token(args.user)
    else:
        serve(args.port)


if __name__ == "__main__":
    load_dotenv()
    main()
