import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from agent.store import role_of
from rag.store import connect
from services.api.app import create_app
from services.api.tokens import User, check_secret, make_mcp_token, make_token
from services.api.units import RESIDENTS_CSV, units_of
from services.server import serve


def seeded_user(user_id: str) -> User:
    with connect() as conn:
        role = role_of(conn, user_id)
    if role is None:
        raise SystemExit(f"There is no user {user_id}")
    return User.model_validate({"user_id": user_id, "role": role})


def print_token(user_id: str) -> None:
    secret = check_secret(os.environ.get("API_TOKEN_SECRET"))
    print(make_token(seeded_user(user_id), secret))


def print_mcp_token(user_id: str, residents: Path) -> None:
    name = "MCP_TOKEN_SECRET"
    secret = check_secret(os.environ.get(name), name)
    if secret == os.environ.get("API_TOKEN_SECRET"):
        # The MCP server could then make tokens for the API.
        raise SystemExit(f"{name} must not be the same as API_TOKEN_SECRET.")
    user = seeded_user(user_id)
    units = units_of(user_id, residents) if user.role == "resident" else []
    print(make_mcp_token(user, units, secret))


def main(argv: list[str] | None = None, residents: Path = RESIDENTS_CSV) -> None:
    parser = argparse.ArgumentParser(prog="python -m services.api")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_command = commands.add_parser(
        "serve", help="run the API, on this computer only"
    )
    serve_command.add_argument("--port", type=int, default=8010)
    token = commands.add_parser("token", help="print a token that lasts 15 minutes")
    token.add_argument("user", help="a seeded user id, such as MGR01")
    mcp_token = commands.add_parser(
        "mcp-token", help="print a token for the MCP server that lasts 5 minutes"
    )
    mcp_token.add_argument("user", help="a seeded user id, such as R0495")
    args = parser.parse_args(argv)
    if args.command == "token":
        print_token(args.user)
    elif args.command == "mcp-token":
        print_mcp_token(args.user, residents)
    else:
        serve(create_app(), args.port)


if __name__ == "__main__":
    load_dotenv()
    main()
