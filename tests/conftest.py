from __future__ import annotations

import io
import json
import logging
import os
from importlib.resources import files as _pkg_files
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest
from mcp.types import TextContent

from rucio_mcp.auth.factory import EnvBasedClientFactory
from rucio_mcp.observability import configure_logging
from rucio_mcp.tools._helpers import RuleSettings

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from mcp.types import CallToolResult


@pytest.fixture
def tool_text() -> Callable[[CallToolResult], str]:
    """Return a helper that extracts a tool's CallToolResult's markdown text block.

    Every rucio_* tool returns exactly one TextContent block alongside its
    (optional) structured_content -- this is the substring-assertion
    equivalent of the plain-string return the tools used to have.
    """

    def _tool_text(result: CallToolResult) -> str:
        block = result.content[0]
        assert isinstance(block, TextContent)
        return block.text

    return _tool_text


@pytest.fixture(scope="session", autouse=True)
def _rucio_config_env() -> Generator[None, None, None]:
    """Set RUCIO_CONFIG to the bundled atlas preset for the test session.

    rucio.common.utils.extract_scope (used by parse_did) initialises
    ScopeExtractionAlgorithms on each call, which reads the rucio config to
    check for multi-VO / policy-package settings.  Without a config file it
    raises ConfigNotFound.  Pointing RUCIO_CONFIG at the bundled atlas.cfg
    gives it a valid [client]-only file; the config_get_bool('common',
    'multi_vo') call then raises NoSectionError, which is caught, and the
    built-in default scope-extraction algorithm is used.
    """
    cfg = Path(str(_pkg_files("rucio_mcp.data").joinpath("atlas.cfg")))
    old = os.environ.get("RUCIO_CONFIG")
    os.environ["RUCIO_CONFIG"] = str(cfg)
    yield
    if old is None:
        os.environ.pop("RUCIO_CONFIG", None)
    else:
        os.environ["RUCIO_CONFIG"] = old


class JsonLog:
    """Everything the root logger wrote as JSON lines since the last ``clear()``."""

    def __init__(self) -> None:
        self.stream = io.StringIO()

    def lines(self) -> list[dict[str, Any]]:
        """Parse each written line; a line that is not JSON fails the test.

        The test client's own request log (loggers ``httpx`` and ``httpx2``)
        is client-side chatter, not the server's output, so it is left out.
        """
        parsed = [json.loads(line) for line in self.stream.getvalue().splitlines()]
        return [line for line in parsed if not line["logger"].startswith("httpx")]

    def clear(self) -> None:
        """Forget what has been written so far."""
        self.stream.truncate(0)
        self.stream.seek(0)


@pytest.fixture
def json_log() -> Generator[JsonLog, None, None]:
    """Route the root logger to a buffer as JSON, restoring it afterwards."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    log = JsonLog()
    configure_logging("info", stream=log.stream)
    yield log
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def mock_rucio_client() -> MagicMock:
    """Return a MagicMock that mimics rucio.client.Client."""
    return MagicMock()


@pytest.fixture
def mock_ctx(mock_rucio_client: MagicMock) -> MagicMock:
    """Return a mock FastMCP Context with a factory-wrapped rucio_client."""
    ctx: MagicMock = MagicMock()
    ctx.request_context.lifespan_context = {
        "client_factory": EnvBasedClientFactory(client=mock_rucio_client),
        "read_only": False,
        "rule_settings": RuleSettings(),
    }
    return ctx


@pytest.fixture
def mock_ctx_readonly(mock_rucio_client: MagicMock) -> MagicMock:
    """Return a mock FastMCP Context with read_only=True."""
    ctx: MagicMock = MagicMock()
    ctx.request_context.lifespan_context = {
        "client_factory": EnvBasedClientFactory(client=mock_rucio_client),
        "read_only": True,
        "rule_settings": RuleSettings(),
    }
    return ctx


def pytest_addoption(parser: Any) -> None:
    """Add command line options for test categories."""
    parser.addoption(
        "--runslow", action="store_true", default=False, help="run slow tests"
    )


def pytest_collection_modifyitems(config, items):
    """Skip tests based on command line options."""
    # Skip slow tests unless --runslow option is given
    if not config.getoption("--runslow"):
        skip_slow = pytest.mark.skip(reason="need --runslow option to run")
        for item in items:
            if "slow" in item.keywords:
                item.add_marker(skip_slow)
