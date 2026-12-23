import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from ingest.csv_io import read_rows
from services.api.tokens import User, make_mcp_token
from services.api.units import units_of
from services.pms.data import Records, load
from services.tests.conftest import SECRET

Ask = Callable[[str, str], dict[str, Any]]


@pytest.fixture
def ask_as(mcp_url: str) -> Iterator[Callable[[User, list[str]], Ask]]:
    with httpx.Client(timeout=10) as client:

        def signed_in(user: User, units: list[str]) -> Ask:
            headers = {
                "Authorization": f"Bearer {make_mcp_token(user, units, SECRET)}",
                "Accept": "application/json, text/event-stream",
            }

            def ask(building: str, unit_id: str) -> dict[str, Any]:
                arguments = {"building": building, "unit_id": unit_id}
                params = {"name": "get_unit_arrears", "arguments": arguments}
                call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
                reply = client.post(
                    mcp_url, json=call | {"params": params}, headers=headers
                )
                return result_of(reply)

            return ask

        yield signed_in


def result_of(reply: httpx.Response) -> dict[str, Any]:
    """The server may answer as an event stream, with the JSON after `data:`."""
    assert reply.status_code == 200, reply.text
    text = reply.text
    if reply.headers["content-type"].startswith("text/event-stream"):
        text = next(
            line.removeprefix("data:")
            for line in text.splitlines()
            if line.startswith("data:") and "result" in line
        )
    result: dict[str, Any] = json.loads(text)["result"]
    return result


@pytest.fixture(scope="module")
def records(files: Path) -> Records:
    return load(files)


def test_manager_gets_the_same_arrears_for_every_unit(
    ask_as: Callable[[User, list[str]], Ask], records: Records
) -> None:
    ask = ask_as(User(user_id="MGR01", role="manager"), [])
    assert len(records.units) == 620
    for unit in records.units:
        expected = records.arrears(unit).model_dump(mode="json")
        assert ask(*unit)["structuredContent"] == expected


def test_every_resident_sees_their_own_units_and_not_the_next(
    ask_as: Callable[[User, list[str]], Ask], records: Records, files: Path
) -> None:
    every = sorted(records.units)
    residents = {row["resident_id"] for row in read_rows(files / "residents.csv")}
    assert len(residents) == 760
    for resident in residents:
        own = [
            (building, unit_id)
            for building, unit_id in (
                name.split("/") for name in units_of(resident, files / "residents.csv")
            )
        ]
        ask = ask_as(
            User(user_id=resident, role="resident"), ["/".join(unit) for unit in own]
        )
        for unit in own:
            assert ask(*unit)["structuredContent"]["unit_id"] == unit[1]
        after = (every.index(own[0]) + 1) % len(every)
        neighbour = next(u for u in every[after:] + every if u not in own)
        assert ask(*neighbour)["isError"] is True


def test_reply_names_no_resident(
    ask_as: Callable[[User, list[str]], Ask], records: Records, files: Path
) -> None:
    ask = ask_as(User(user_id="MGR01", role="manager"), [])
    rows = read_rows(files / "residents.csv")[:100]
    for row in rows:
        reply = json.dumps(ask(row["building"], row["unit_id"]))
        for field in ("resident_id", "name", "ic_number", "phone"):
            assert not row[field] or row[field] not in reply
