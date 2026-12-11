"""Tool calls must not serialize on the event loop."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any

import anyio
import pytest
from mcp.server.mcpserver import MCPServer

from rucio_mcp.tools._helpers import set_max_concurrency
from rucio_mcp.tools.ping import register

if TYPE_CHECKING:
    from collections.abc import Generator
    from unittest.mock import MagicMock

_CALLS = 8
_DELAY = 0.2


@pytest.fixture
def ping_tool() -> Any:
    mcp = MCPServer("test")
    register(mcp, transport="stdio")
    return {tool.name: tool for tool in mcp._tool_manager.list_tools()}["rucio_ping"].fn


@pytest.fixture(autouse=True)
def _restore_default_concurrency() -> Generator[None, None, None]:
    yield
    set_max_concurrency(16)


async def _fan_out(tool: Any, ctx: Any) -> None:
    async with anyio.create_task_group() as tg:
        for _ in range(_CALLS):
            tg.start_soon(lambda: tool(ctx=ctx))


class TestToolConcurrency:
    async def test_blocking_rucio_calls_overlap(
        self, ping_tool: Any, mock_ctx: MagicMock, mock_rucio_client: MagicMock
    ) -> None:
        def slow_ping() -> dict[str, str]:
            time.sleep(_DELAY)
            return {"version": "35.0.0"}

        mock_rucio_client.ping.side_effect = slow_ping

        started = time.perf_counter()
        await _fan_out(ping_tool, mock_ctx)
        elapsed = time.perf_counter() - started

        # Serialized on the event loop this would take _CALLS * _DELAY = 1.6 s.
        assert elapsed < _CALLS * _DELAY / 2

    async def test_max_concurrency_bounds_in_flight_calls(
        self, ping_tool: Any, mock_ctx: MagicMock, mock_rucio_client: MagicMock
    ) -> None:
        limit = 2
        set_max_concurrency(limit)
        lock = threading.Lock()
        in_flight = 0
        peak = 0

        def _slow_ping() -> dict[str, str]:
            nonlocal in_flight, peak
            with lock:
                in_flight += 1
                peak = max(peak, in_flight)
            time.sleep(0.05)
            with lock:
                in_flight -= 1
            return {"version": "35.0.0"}

        mock_rucio_client.ping.side_effect = _slow_ping

        await _fan_out(ping_tool, mock_ctx)

        assert peak == limit
