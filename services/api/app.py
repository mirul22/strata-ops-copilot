import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict, Field

from agent.messages import MESSAGES_JSONL
from agent.mock import drafter_from_env
from agent.runs import Setup
from rag.ask import answer_question
from rag.llm import provider_from_env
from services.api import requests, tickets
from services.api.auth import CurrentUser, Database
from services.api.errors import add_error_replies, model_errors
from services.api.office_tools import MCP_URL, OfficeTools
from services.api.tokens import check_secret, mcp_secret
from services.api.units import RESIDENTS_CSV


class Question(BaseModel):
    # A field that is not listed, such as a user id, is refused.
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)
    building: Literal["MER", "CEM", "SER"]


class Answer(BaseModel):
    answer: str


def ask(body: Question, request: Request, user: CurrentUser, conn: Database) -> Answer:
    provider = request.app.state.provider
    with model_errors():
        result = answer_question(conn, body.question, provider, body.building)
    return Answer(answer=result.text)


def create_app(
    messages: Path = MESSAGES_JSONL, residents: Path = RESIDENTS_CSV
) -> FastAPI:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is not set. See .env.example.")
    app = FastAPI(title="Strata OPS Copilot")
    app.state.secret = check_secret(os.environ.get("API_TOKEN_SECRET"))
    app.state.provider = provider_from_env()
    app.state.setup = Setup(database_url, messages, drafter_from_env())
    app.state.tools = OfficeTools(
        os.environ.get("MCP_URL", MCP_URL), mcp_secret(), residents
    )
    app.post("/ask")(ask)
    app.include_router(tickets.router)
    app.include_router(requests.router)
    add_error_replies(app)
    return app
