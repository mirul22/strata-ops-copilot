from pathlib import Path

import pytest

from services.pms.__main__ import main
from services.pms.tests.conftest import KEY


def test_service_listens_on_this_computer_only_on_port_8020(
    files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setenv("PMS_API_KEY", KEY)
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append(options))
    monkeypatch.setattr("services.server.port_in_use", lambda port: False)
    main(["serve"], files)
    assert calls == [{"host": "127.0.0.1", "port": 8020}]
