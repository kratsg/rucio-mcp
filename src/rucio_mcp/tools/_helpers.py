"""Shared helpers for MCP tool implementations."""

from __future__ import annotations

import functools
import itertools
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar

from anyio import CapacityLimiter, to_thread
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field, model_validator
from rucio.common.exception import RucioException
from rucio.common.utils import extract_scope

from rucio_mcp.metrics import TOOL_ERRORS, current_tool_labels
from rucio_mcp.observability import client_timing_var

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

P = ParamSpec("P")
T = TypeVar("T")

DEFAULT_MAX_CONCURRENCY = 16


class _ToolLimiter:
    """Hand out the shared :class:`CapacityLimiter` bounding threaded tool calls.

    anyio limiters can only be built inside a running event loop, so the
    limiter is created lazily by the first tool call rather than at import time.
    """

    def __init__(self) -> None:
        self._max_concurrency = DEFAULT_MAX_CONCURRENCY
        self._limiter: CapacityLimiter | None = None

    def configure(self, max_concurrency: int) -> None:
        self._max_concurrency = max_concurrency
        self._limiter = None

    def get(self) -> CapacityLimiter:
        if self._limiter is None:
            self._limiter = CapacityLimiter(self._max_concurrency)
        return self._limiter


_tool_limiter = _ToolLimiter()


def set_max_concurrency(max_concurrency: int) -> None:
    """Bound how many tool calls may run rucio I/O in worker threads at once."""
    _tool_limiter.configure(max_concurrency)


def offload(func: Callable[P, T]) -> Callable[P, Awaitable[T]]:
    """Turn a blocking tool function into an async one that runs in a worker thread.

    The synchronous ``rucio.client.Client`` (and client construction, which may
    authenticate) performs network I/O; running it on the event loop would let
    one slow call stall every other session. The whole tool body, including
    iterator consumption and pagination, runs in a thread bounded by
    :func:`set_max_concurrency` so a client fan-out cannot swamp the Rucio
    servers either. Exceptions propagate unchanged.
    """

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return await to_thread.run_sync(
            functools.partial(func, *args, **kwargs), limiter=_tool_limiter.get()
        )

    return wrapper


DEFAULT_MAX_RULE_COPIES = 2
DEFAULT_MAX_RULE_LIFETIME = 30 * 24 * 3600  # 30 days, in seconds


@dataclass(frozen=True)
class RuleSettings:
    """Operator-set bounds on the replication rule tools.

    Defaults are conservative: an agent cannot create permanent or heavily
    replicated rules, purge replicas, or use admin tools unless the operator
    opts in.

    Attributes:
        max_copies: Largest ``copies`` ``rucio_add_rule`` accepts; 0 disables
            the cap.
        max_lifetime: Largest rule lifetime in seconds ``rucio_add_rule``
            accepts. 0 disables the cap, which also permits ``lifetime=0``
            (no expiry).
        allow_purge_replicas: Whether ``rucio_delete_rule`` may purge replicas.
        enable_admin_tools: Whether the rule approve/deny tools are listed.
    """

    max_copies: int = DEFAULT_MAX_RULE_COPIES
    max_lifetime: int = DEFAULT_MAX_RULE_LIFETIME
    allow_purge_replicas: bool = False
    enable_admin_tools: bool = False


DEFAULT_RULE_SETTINGS = RuleSettings()


def parse_did(did: str) -> tuple[str, str]:
    """Split a DID string into ``(scope, name)`` using Rucio's scope extraction.

    Delegates to :func:`rucio.common.utils.extract_scope`, which honours the
    site's configured ``extract_scope`` policy package (``[common]`` or
    ``[policy]`` section in ``rucio.cfg``).  When no policy is configured the
    built-in default algorithm is used: single-colon DIDs are split on the
    colon; colon-less dotted DIDs extract the scope from the leading dot-part(s)
    (with ``user.*`` / ``group.*`` using the first two parts); a trailing ``/``
    is stripped from the name.

    Args:
        did: A data identifier string.

    Returns:
        A ``(scope, name)`` tuple.

    Raises:
        ValueError: If the scope/name cannot be extracted from ``did``
            (e.g. more than one colon, or empty scope/name component).
    """
    try:
        scope, name = extract_scope(did)
    except RucioException as exc:
        raise ValueError(str(exc)) from exc
    return scope, name


def human_bytes(n: float | None) -> str:
    """Convert a byte count to a human-readable string.

    Uses binary units (1024-based): B, KB, MB, GB, TB, PB.

    Examples:
        >>> human_bytes(0)
        '0 B'
        >>> human_bytes(50000000000000)
        '45.47 TB'
        >>> human_bytes(None)
        'N/A'
    """
    if n is None:
        return "N/A"
    n = int(n)
    if n == 0:
        return "0 B"
    negative = n < 0
    n = abs(n)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1024 or unit == "PB":
            result = f"{n:.2f} {unit}" if unit != "B" else f"{int(n)} B"
            return f"-{result}" if negative else result
        n /= 1024
    return f"{n:.2f} PB"  # unreachable but satisfies type checker


def pagination_banner(shown: int, offset: int, has_more: bool) -> str:
    """Build the first-line banner stating which results a page covers.

    Leading with coverage (rather than trailing a footer) keeps agents from
    mistaking a truncated page for the complete answer.

    Args:
        shown: Number of items on this page.
        offset: Number of items skipped before this page.
        has_more: Whether further results exist beyond this page.

    Returns:
        A one-line banner followed by a blank line.
    """
    if has_more:
        coverage = f"more available; pass offset={offset + shown} for the next page"
    else:
        coverage = "all results"
    return f"Showing {offset + 1}\u2013{offset + shown} ({coverage})\n\n"


def paginate_iter(
    it: Any,
    limit: int,
    offset: int = 0,
) -> tuple[list[Any], str, bool]:
    """Consume an iterator up to ``offset + limit + 1`` items for pagination.

    More efficient than materializing the full iterator. The extra item lets
    the banner state definitively whether more results exist.

    Args:
        it: An iterable to consume.
        limit: Maximum items to return per page.
        offset: Number of items to skip before collecting results.

    Returns:
        A tuple of ``(page_items, banner_text, has_more)``.
    """
    # consume offset items first, then up to limit+1 to detect "more"
    consumed = list(itertools.islice(it, offset + limit + 1))
    window = consumed[offset : offset + limit + 1]
    has_more = len(window) > limit
    page = window[:limit]
    return page, pagination_banner(len(page), offset, has_more), has_more


def build_hints(hints: list[str]) -> str:
    """Build a 'Next steps' footer from a list of hint strings.

    Args:
        hints: List of hint strings. Empty list returns empty string.

    Returns:
        A formatted markdown block, or empty string if no hints.
    """
    if not hints:
        return ""
    lines = "\n".join(f"- {h}" for h in hints)
    return f"\n\n**Next steps:**\n{lines}"


class HintedResult(BaseModel):
    """Base of every tool result model.

    ``hints`` repeats the strings rendered by :func:`build_hints` in the
    markdown text so clients that only read ``structuredContent`` still see
    the next-step guidance.
    """

    hints: list[str] = Field(default_factory=list)


class PagedResult(HintedResult):
    """Base of paginated tool result models.

    ``next_offset`` is the ``offset`` to pass for the next page, or ``None`` on
    the last page. :func:`paginate_iter` sets ``truncated`` only when the page
    is full, so the next page always starts at ``offset + limit``.
    """

    offset: int
    limit: int
    truncated: bool
    next_offset: int | None = None

    @model_validator(mode="after")
    def _set_next_offset(self) -> PagedResult:
        self.next_offset = self.offset + self.limit if self.truncated else None
        return self


def error_result(message: str) -> CallToolResult:
    """Wrap a pre-formatted message as an ``is_error`` ``CallToolResult``.

    For error paths that build their own message directly (e.g. a
    ``parse_did`` ``ValueError``, or a handful of ad hoc validation
    messages) rather than classifying a caught exception -- see
    :func:`classify_error` for that case. No ``structured_content`` is
    set: an error result carries no structured payload (mcp SDK's
    ``convert_result`` only validates ``structured_content`` against the
    tool's output model when ``is_error`` is false).
    """
    return CallToolResult(
        content=[TextContent(type="text", text=message)], is_error=True
    )


def classify_error(exc: Exception) -> CallToolResult:
    """Return an actionable ``is_error`` result with recovery guidance.

    Pattern-matches on exception type name and message text to provide
    specific recovery steps rather than a bare traceback string. No
    ``structured_content`` is set -- see :func:`error_result`.

    Args:
        exc: The caught exception.

    Returns:
        An ``is_error`` ``CallToolResult`` with recovery guidance.
    """
    exc_type = type(exc).__name__
    exc_msg = str(exc)

    # Match on exception type name and message substrings
    msg_lower = exc_msg.lower()
    type_lower = exc_type.lower()

    if (
        "dataidentifiernotfound" in type_lower
        or "data identifier not found" in msg_lower
    ):
        category = "did_not_found"
        guidance = (
            "The DID does not exist in Rucio. "
            "Use `rucio_list_dids` with a wildcard pattern to search for it."
        )
    elif "rsenotfound" in type_lower or "rse not found" in msg_lower:
        category = "rse_not_found"
        guidance = (
            "The RSE name is not recognised. "
            "Use `rucio_list_rses` to find valid RSE names or expressions."
        )
    elif "rulenotfound" in type_lower or "rule not found" in msg_lower:
        category = "rule_not_found"
        guidance = (
            "The rule ID does not exist or has been deleted. "
            "Use `rucio_list_did_rules <did>` to find valid rule IDs."
        )
    elif "duplicaterule" in type_lower or "duplicate rule" in msg_lower:
        category = "duplicate_rule"
        guidance = (
            "A rule with the same parameters already exists. "
            "Use `rucio_list_did_rules <did>` to inspect the existing rule."
        )
    elif (
        "insufficientaccountlimit" in type_lower
        or "quota" in msg_lower
        or "account limit" in msg_lower
    ):
        category = "quota"
        guidance = (
            "Your account has insufficient quota for this operation. "
            "Use `rucio_get_local_account_limits` to check your quotas and "
            "`rucio_get_local_account_usage` to see current consumption."
        )
    elif (
        "accessdenied" in type_lower
        or "access denied" in msg_lower
        or "not allowed" in msg_lower
        or "permission" in msg_lower
    ):
        category = "access_denied"
        guidance = (
            "Access denied. Use `rucio_whoami` to verify your authenticated account."
        )
    elif (
        "ssl" in type_lower
        or "ssl" in msg_lower
        or "proxy" in msg_lower
        or "certificate" in msg_lower
        or "x509" in msg_lower
    ):
        category = "ssl_proxy"
        guidance = (
            "SSL or certificate error. Use `rucio_ping` to check server connectivity."
        )
    elif (
        "connectionerror" in type_lower
        or "connection" in msg_lower
        or "timeout" in msg_lower
        or "database" in type_lower
    ):
        category = "network"
        guidance = (
            "Network or server error — this may be transient. "
            "Use `rucio_ping` to check server connectivity and try again."
        )
    else:
        site, tool = current_tool_labels.get()
        TOOL_ERRORS.labels(site=site, tool=tool, category="other").inc()
        return error_result(f"Error: {exc_msg}")

    site, tool = current_tool_labels.get()
    TOOL_ERRORS.labels(site=site, tool=tool, category=category).inc()
    return error_result(f"Error: {exc_msg}\n\n**Recovery:** {guidance}")


_READ_ONLY_ERROR = (
    "Error: server is running in read-only mode (--read-only flag). "
    "This operation modifies Rucio state and is not permitted."
)


def check_write_allowed(lifespan_context: dict[str, Any]) -> CallToolResult | None:
    """Return an ``is_error`` result if write operations are disabled, else None."""
    if lifespan_context.get("read_only"):
        return error_result(_READ_ONLY_ERROR)
    return None


# Columns shared by the rule-list renderers in rules.py and subscriptions.py.
RULE_LIST_KEYS: list[str] = [
    "id",
    "state",
    "rse_expression",
    "account",
    "copies",
    "expires_at",
    "locks_ok_cnt",
    "locks_replicating_cnt",
    "locks_stuck_cnt",
]


# Fields whose values should be treated as byte counts for humanization.
_DEFAULT_BYTE_KEYS: frozenset[str] = frozenset(
    {
        "bytes",
        "bytes_limit",
        "bytes_remaining",
        "used",
        "free",
        "total",
        "available_bytes",
        "rse_used",
    }
)


def format_dict(
    data: dict[str, Any],
    include_keys: list[str] | None = None,
    byte_keys: frozenset[str] | None = None,
) -> str:
    """Format a dict as a markdown key-value bullet list.

    Args:
        data: The dict to format.
        include_keys: If provided, only render these keys in this order.
            Keys absent from ``data`` are silently skipped.
            If ``None``, all non-None values are rendered (original behavior).
        byte_keys: Set of key names whose values should be humanized via
            ``human_bytes()``. Defaults to ``_DEFAULT_BYTE_KEYS``.
    """
    if byte_keys is None:
        byte_keys = _DEFAULT_BYTE_KEYS

    if include_keys is not None:
        pairs = [(k, data[k]) for k in include_keys if k in data]
    else:
        pairs = [(k, v) for k, v in data.items() if v is not None]

    lines = []
    for k, v in pairs:
        if v is None:
            continue
        display = (
            human_bytes(v) if k in byte_keys and isinstance(v, (int, float)) else v
        )
        lines.append(f"- **{k}:** {display}")
    return "\n".join(lines)


def _format_markdown_table(
    items: list[dict[str, Any]],
    keys: list[str],
    byte_keys: frozenset[str] | None = None,
) -> str:
    """Render a list of dicts as a markdown table."""
    if byte_keys is None:
        byte_keys = _DEFAULT_BYTE_KEYS

    def _cell(item: dict[str, Any], k: str) -> str:
        v = item.get(k, "")
        if k in byte_keys and isinstance(v, (int, float)):
            return human_bytes(v)
        return str(v) if v is not None else ""

    header = "| " + " | ".join(str(k) for k in keys) + " |"
    separator = "| " + " | ".join("---" for _ in keys) + " |"
    rows = ["| " + " | ".join(_cell(item, k) for k in keys) + " |" for item in items]
    return "\n".join([header, separator, *rows])


def format_list(
    items: list[Any],
    include_keys: list[str] | None = None,
    byte_keys: frozenset[str] | None = None,
) -> str:
    """Format a list of items as markdown.

    If all items are dicts with the same keys, renders as a markdown table.
    Otherwise renders as a bulleted list.

    Args:
        items: List of items to format.
        include_keys: If provided, only render these columns (in this order).
            Applied only when rendering as a table. For bullet-list fallback,
            also filters to these keys.
        byte_keys: Set of key names to humanize as byte counts.
            Defaults to ``_DEFAULT_BYTE_KEYS``.
    """
    if byte_keys is None:
        byte_keys = _DEFAULT_BYTE_KEYS

    if not items:
        return ""

    if all(isinstance(item, dict) for item in items):
        all_keys = list(items[0].keys())
        if all(list(item.keys()) == all_keys for item in items):
            keys = include_keys if include_keys is not None else all_keys
            # filter to only keys that actually exist in the data
            keys = [k for k in keys if k in all_keys]
            return _format_markdown_table(items, keys, byte_keys=byte_keys)

    lines = []
    for item in items:
        if isinstance(item, dict):
            if include_keys is not None:
                pairs = [(k, item[k]) for k in include_keys if k in item]
            else:
                pairs = list(item.items())
            parts = []
            for k, v in pairs:
                if v is None:
                    continue
                display = (
                    human_bytes(v)
                    if k in byte_keys and isinstance(v, (int, float))
                    else v
                )
                parts.append(f"**{k}:** {display}")
            lines.append("- " + ", ".join(parts))
        else:
            lines.append(f"- {item}")
    return "\n".join(lines)


def get_rucio_client(ctx: Any) -> Any:
    """Return the rucio.Client for the current request via the lifespan factory.

    The time taken is added to the call's ``client_ms`` on the ``tool.call`` line.
    """
    factory = ctx.request_context.lifespan_context["client_factory"]
    timing = client_timing_var.get()
    started = time.perf_counter()
    try:
        return factory.get_client(ctx)
    finally:
        if timing is not None:
            timing.add(time.perf_counter() - started)
