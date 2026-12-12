"""Tools for querying file and dataset replica locations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from mcp.server.mcpserver import Context, MCPServer  # noqa: TC002
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel

if TYPE_CHECKING:
    from collections.abc import Iterator

from rucio_mcp.tools._helpers import (
    build_hints,
    classify_error,
    error_result,
    format_list,
    get_rucio_client,
    get_scopes,
    offload,
    paginate_iter,
    parse_did,
)

_DATASET_REPLICA_KEYS = ["rse", "available_bytes", "available_length", "state"]
_DATASET_REPLICA_BYTE_KEYS = frozenset({"available_bytes"})


class RucioListReplicasResult(BaseModel):
    """Structured result of ``rucio_list_replicas``."""

    dids: list[str]
    replicas: list[dict[str, Any]]
    offset: int
    limit: int
    truncated: bool


class RucioListContainerReplicasResult(BaseModel):
    """Structured result of ``rucio_list_container_replicas``."""

    did: str
    replicas: list[dict[str, Any]]
    offset: int
    limit: int
    truncated: bool


class RucioListDatasetReplicasResult(BaseModel):
    """Structured result of ``rucio_list_dataset_replicas``."""

    did: str
    replicas: list[dict[str, Any]]
    offset: int
    limit: int
    truncated: bool


def _format_file_replicas(replicas: list[dict[str, Any]]) -> str:
    """Format list_replicas output as markdown.

    Each replica entry includes the file DID as a heading and its physical
    locations (PFNs) as a bulleted list grouped by RSE.
    """
    lines = []
    for replica in replicas:
        scope = replica.get("scope", "")
        name = replica.get("name", "")
        lines.append(f"### `{scope}:{name}`")
        pfns: dict[str, Any] = replica.get("pfns", {})
        if pfns:
            for pfn, info in pfns.items():
                rse = (
                    info.get("rse", "unknown") if isinstance(info, dict) else "unknown"
                )
                lines.append(f"- **{rse}:** `{pfn}`")
        else:
            lines.append("- *(no replicas available)*")
        lines.append("")
    return "\n".join(lines).rstrip()


def register(mcp: MCPServer) -> None:
    """Register replica tools with the MCP server."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List file replicas", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_replicas(
        dids: str,
        protocols: str = "",
        rse_expression: str = "",
        sort: str = "",
        all_states: bool = False,
        limit: int = 20,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListReplicasResult]:
        """List physical replica locations (PFNs) for files in a DID.

        Returns the physical file names (PFNs) for each file, grouped by RSE.
        This is the primary tool for finding where data is physically stored
        and generating access URLs for grid jobs or local downloads.

        Args:
            dids: One or more space-separated DIDs in ``scope:name`` format.
                Each DID can be a file, dataset, or container.
            protocols: Comma-separated list of protocols to return PFNs for.
                Examples: ``root``, ``https``, ``srm``, ``davs``.
                If empty, all available protocols are returned.
            rse_expression: RSE expression to filter replicas by storage site.
                Examples: ``CERN-PROD_DATADISK``,
                ``type=DISK&tier=1&country=US``.
            sort: Replica sorting strategy. One of: ``geoip``, ``random``,
                or empty string (no sorting).
            all_states: If True, include unavailable replicas as well.
            limit: Maximum number of files to return PFNs for (default 20).
            offset: Number of files to skip for pagination.
        """
        did_list = dids.split()
        parsed = []
        for did in did_list:
            try:
                scope, name = parse_did(did, scopes=get_scopes(ctx))
            except ValueError as exc:
                return error_result(str(exc))
            parsed.append({"scope": scope, "name": name})

        kwargs: dict[str, Any] = {"all_states": all_states}
        if protocols:
            kwargs["schemes"] = [p.strip() for p in protocols.split(",")]
        if rse_expression:
            kwargs["rse_expression"] = rse_expression
        if sort:
            kwargs["sort"] = sort

        client = get_rucio_client(ctx)
        try:
            it = client.list_replicas(parsed, **kwargs)
            results, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not results:
            return CallToolResult(
                content=[TextContent(type="text", text="No replicas found.")],
                structured_content=RucioListReplicasResult(
                    dids=did_list,
                    replicas=[],
                    offset=offset,
                    limit=limit,
                    truncated=False,
                ).model_dump(mode="json"),
            )

        hints = build_hints(
            ["Use `rucio_list_dataset_replicas <did>` for a summary view per RSE"]
        )
        text = banner + _format_file_replicas(results) + hints
        payload = RucioListReplicasResult(
            dids=did_list,
            replicas=results,
            offset=offset,
            limit=limit,
            truncated=has_more,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List container replicas", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_container_replicas(
        did: str,
        deep: bool = False,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListContainerReplicasResult]:
        """Show dataset-level replica availability for all datasets in a container.

        Walks the immediate children of a container DID and aggregates
        ``list_dataset_replicas`` results across all child datasets. Use this
        when ``rucio_list_dataset_replicas`` returns empty because the DID is a
        container rather than a plain dataset.

        Args:
            did: The container in ``scope:name`` format.
            deep: If True, check individual file availability for each child
                dataset (slower but accurate).
            limit: Maximum number of RSE rows to return in total (default 50).
            offset: Number of RSE rows to skip for pagination.
        """
        try:
            scope, name = parse_did(did, scopes=get_scopes(ctx))
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)

        def _child_replicas() -> Iterator[dict[str, Any]]:
            # Lazily walks children so paginate_iter can stop early once it
            # has enough rows, instead of calling list_dataset_replicas for
            # every child up front.
            for child in client.list_content(scope, name):
                child_scope = child.get("scope", scope)
                child_name = child.get("name", "")
                if child_name:
                    yield from client.list_dataset_replicas(
                        child_scope, child_name, deep=deep
                    )

        try:
            page, banner, has_more = paginate_iter(
                _child_replicas(), limit=limit, offset=offset
            )
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            return CallToolResult(
                content=[
                    TextContent(
                        type="text",
                        text="No dataset replicas found for container children.",
                    )
                ],
                structured_content=RucioListContainerReplicasResult(
                    did=did, replicas=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = build_hints(
            [
                f"Use `rucio_list_replicas {did}` for per-file PFN details",
                f"Use `rucio_list_did_rules {did}` to see replication rules",
            ]
        )
        text = (
            banner
            + format_list(
                page,
                include_keys=_DATASET_REPLICA_KEYS,
                byte_keys=_DATASET_REPLICA_BYTE_KEYS,
            )
            + hints
        )
        payload = RucioListContainerReplicasResult(
            did=did, replicas=page, offset=offset, limit=limit, truncated=has_more
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List dataset replicas", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_dataset_replicas(
        did: str,
        deep: bool = False,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListDatasetReplicasResult]:
        """Show dataset-level replica availability across RSEs.

        Returns a summary of how much of the dataset is available at each
        Rucio Storage Element (RSE), including available bytes and file count.
        Use this to find which sites have the dataset before submitting jobs.

        Args:
            did: The dataset or container in ``scope:name`` format.
            deep: If True, check individual file availability rather than
                relying on the dataset-level counters (slower but accurate).
            limit: Maximum number of RSEs to return (default 50).
            offset: Number of RSEs to skip for pagination.
        """
        try:
            scope, name = parse_did(did, scopes=get_scopes(ctx))
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_dataset_replicas(scope, name, deep=deep)
            page, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            hints = build_hints(
                [
                    f"If {did} is a container DID, use `rucio_list_container_replicas {did}` instead",
                ]
            )
            return CallToolResult(
                content=[
                    TextContent(type="text", text="No dataset replicas found." + hints)
                ],
                structured_content=RucioListDatasetReplicasResult(
                    did=did, replicas=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = build_hints(
            [
                f"Use `rucio_list_replicas {did}` for per-file PFN details",
                f"Use `rucio_list_did_rules {did}` to see replication rules",
                (
                    f"If results look incomplete and {did} is a container, use "
                    f"`rucio_list_content {did}` to find child datasets and check their replicas individually."
                ),
            ]
        )
        text = (
            banner
            + format_list(
                page,
                include_keys=_DATASET_REPLICA_KEYS,
                byte_keys=_DATASET_REPLICA_BYTE_KEYS,
            )
            + hints
        )
        payload = RucioListDatasetReplicasResult(
            did=did, replicas=page, offset=offset, limit=limit, truncated=has_more
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )
