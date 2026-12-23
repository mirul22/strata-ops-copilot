import argparse
from pathlib import Path

from dotenv import load_dotenv

from services.pms.app import create_app
from services.pms.data import INGEST_OUT
from services.server import serve


def main(argv: list[str] | None = None, folder: Path = INGEST_OUT) -> None:
    parser = argparse.ArgumentParser(prog="python -m services.pms")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_command = commands.add_parser(
        "serve", help="run the property API, on this computer only"
    )
    serve_command.add_argument("--port", type=int, default=8020)
    args = parser.parse_args(argv)
    serve(create_app(folder), args.port)


if __name__ == "__main__":
    load_dotenv()
    main()
