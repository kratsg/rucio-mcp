"""Tools for Data IDentifier (DID) discovery and inspection."""

from __future__ import annotations

import datetime as dt  # noqa: TC003
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer  # noqa: TC002
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from rucio_mcp.tools._helpers import (
    HintedResult,
    PagedResult,
    build_hints,
    classify_error,
    error_result,
    format_dict,
    format_list,
    get_rucio_client,
    offload,
    paginate_iter,
    parse_did,
)

_STAT_KEYS = [
    "scope",
    "name",
    "type",
    "bytes",
    "length",
    "account",
    "open",
    "monotonic",
    "created_at",
    "updated_at",
]

_CONTENT_KEYS = ["scope", "name", "type", "bytes", "length"]


class RucioListDidsResult(PagedResult):
    """Structured result of ``rucio_list_dids``."""

    did_pattern: str
    did_type: str
    dids: list[str]


class RucioGetDidResult(HintedResult):
    """Structured result of ``rucio_get_did``."""

    scope: str | None = None
    name: str | None = None
    type: str | None = None
    bytes: int | None = None
    length: int | None = None
    account: str | None = None
    open: bool | None = None
    monotonic: bool | None = None
    created_at: dt.datetime | None = None
    updated_at: dt.datetime | None = None


class RucioListContentResult(PagedResult):
    """Structured result of ``rucio_list_content``."""

    did: str
    content: list[dict[str, Any]]


class RucioListFilesResult(PagedResult):
    """Structured result of ``rucio_list_files``."""

    did: str
    long: bool
    files: list[dict[str, Any]]


class RucioGetMetadataResult(HintedResult):
    """Structured result of ``rucio_get_metadata``."""

    did: str
    plugin: str
    metadata: dict[str, Any]


class RucioListParentDidsResult(PagedResult):
    """Structured result of ``rucio_list_parent_dids``."""

    did: str
    parents: list[dict[str, Any]]


def register(mcp: MCPServer) -> None:
    """Register DID tools with the MCP server."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Search DIDs", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_dids(
        did_pattern: str,
        did_type: str = "collection",
        recursive: bool = False,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListDidsResult]:
        """Search for ATLAS datasets and containers matching a wildcard pattern.

        Returns a list of matching DIDs in ``scope:name`` format. For physics
        analysis, containers (dataset containers) are the typical target —
        they group all datasets from a single production campaign.

        Args:
            did_pattern: Pattern in ``scope:name_pattern`` format. Wildcards
                (``*``) are supported in the name portion.
                Examples:
                  ``mc20_13TeV:mc20_13TeV.700320.*DAOD_PHYS*``
                  ``data15_13TeV:data15_13TeV.*periodAllYear*DAOD_PHYSLITE*``
            did_type: Type filter. One of: ``all``, ``collection``,
                ``dataset``, ``container``, ``file``. Default: ``collection``.
            recursive: Whether to list DIDs recursively into containers.
            limit: Maximum number of results to return (default 50).
            offset: Number of results to skip for pagination.

        """
        try:
            scope, name = parse_did(did_pattern)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_dids(
                scope,
                {"name": name},
                did_type=did_type,
                recursive=recursive,
            )
            results, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not results:
            return CallToolResult(
                content=[
                    TextContent(type="text", text="No DIDs found matching the pattern.")
                ],
                structured_content=RucioListDidsResult(
                    did_pattern=did_pattern,
                    did_type=did_type,
                    dids=[],
                    offset=offset,
                    limit=limit,
                    truncated=False,
                ).model_dump(mode="json"),
            )

        did_names = [
            f"{scope}:{r['name']}" if isinstance(r, dict) else f"{scope}:{r}"
            for r in results
        ]
        lines = "\n".join(f"- `{d}`" for d in did_names)
        hints = [
            "Use `rucio_get_did <scope:name>` to inspect a specific DID",
            "Use `rucio_list_dataset_replicas <scope:name>` to find where it is stored",
            "Use `rucio_list_did_rules <scope:name>` to see replication rules",
        ]
        payload = RucioListDidsResult(
            hints=hints,
            did_pattern=did_pattern,
            did_type=did_type,
            dids=did_names,
            offset=offset,
            limit=limit,
            truncated=has_more,
        )
        return CallToolResult(
            content=[
                TextContent(type="text", text=banner + lines + build_hints(hints))
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get DID details", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_get_did(
        did: str,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioGetDidResult]:
        """Return attributes and status for a DID.

        Shows type, bytes, length (number of files), account, open/closed
        status, and timestamps.

        Args:
            did: The data identifier in ``scope:name`` format.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            result = client.get_did(scope, name, dynamic=True)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        did_type = result.get("type", "")
        if did_type == "CONTAINER":
            hints = [
                (
                    "Container bytes and length do not roll up child datasets; "
                    f"use `rucio_list_content {did}` for immediate children and "
                    f"`rucio_list_files {did}` or `rucio_list_container_replicas {did}` for sizes"
                ),
                f"Use `rucio_list_container_replicas {did}` to find where it is stored",
                f"Use `rucio_list_did_rules {did}` to see replication rules",
            ]
        elif did_type == "DATASET":
            hints = [
                f"Use `rucio_list_dataset_replicas {did}` for a summary view per RSE",
                f"Use `rucio_list_replicas {did}` for per-file PFN details",
                f"Use `rucio_list_did_rules {did}` to see replication rules",
            ]
        else:
            hints = [
                f"Use `rucio_list_parent_dids {did}` to find parent datasets",
                f"Use `rucio_list_replicas {did}` to find replica locations",
            ]

        payload = RucioGetDidResult(
            hints=hints, **{k: result.get(k) for k in _STAT_KEYS}
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=format_dict(result, include_keys=_STAT_KEYS)
                    + build_hints(hints),
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List DID contents", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_content(
        did: str,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListContentResult]:
        """List the immediate contents of a container or dataset.

        For a container, returns its child datasets. For a dataset, returns
        its constituent files.

        Args:
            did: The container or dataset in ``scope:name`` format.
            limit: Maximum number of results to return (default 50).
            offset: Number of results to skip for pagination.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_content(scope, name)
            page, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            return CallToolResult(
                content=[TextContent(type="text", text="No contents found.")],
                structured_content=RucioListContentResult(
                    did=did, content=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = ["Use `rucio_get_did <scope:name>` to inspect any child DID"]
        text = (
            banner + format_list(page, include_keys=_CONTENT_KEYS) + build_hints(hints)
        )
        payload = RucioListContentResult(
            hints=hints,
            did=did,
            content=page,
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
            title="List files in a DID", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_files(
        did: str,
        long: bool = False,
        limit: int = 100,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListFilesResult]:
        """List all files contained within a DID.

        Args:
            did: The dataset or container in ``scope:name`` format.
            long: If True, include GUID, adler32 checksum, and file size.
            limit: Maximum number of files to return (default 100).
            offset: Number of files to skip for pagination.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_files(scope, name, long=long)
            page, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            return CallToolResult(
                content=[TextContent(type="text", text="No files found.")],
                structured_content=RucioListFilesResult(
                    did=did,
                    long=long,
                    files=[],
                    offset=offset,
                    limit=limit,
                    truncated=False,
                ).model_dump(mode="json"),
            )

        hints = [f"Use `rucio_list_replicas {did}` to find where files are stored"]
        if long:
            text = banner + format_list(page) + build_hints(hints)
        else:
            text = (
                banner
                + "\n".join(
                    f"- `{r['scope']}:{r['name']}`" for r in page if isinstance(r, dict)
                )
                + build_hints(hints)
            )
        payload = RucioListFilesResult(
            hints=hints,
            did=did,
            long=long,
            files=page,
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
            title="Get DID metadata", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_get_metadata(
        did: str,
        plugin: str = "DID_COLUMN",
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioGetMetadataResult]:
        """Retrieve metadata key-value pairs for a DID.

        Args:
            did: The data identifier in ``scope:name`` format.
            plugin: Metadata plugin. ``DID_COLUMN`` (default) returns standard
                Rucio metadata. ``JSON`` returns user-defined metadata.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            result = client.get_metadata(scope, name, plugin=plugin)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [f"Use `rucio_get_did {did}` for structure and size information"]
        payload = RucioGetMetadataResult(
            hints=hints, did=did, plugin=plugin, metadata=result
        )
        return CallToolResult(
            content=[
                TextContent(type="text", text=format_dict(result) + build_hints(hints))
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List parent DIDs", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_parent_dids(
        did: str,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListParentDidsResult]:
        """List all parent DIDs (containers) that contain the given DID.

        Useful for navigating the DID hierarchy upward from a file or dataset.

        Args:
            did: The data identifier in ``scope:name`` format.
            limit: Maximum number of results to return (default 50).
            offset: Number of results to skip for pagination.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_parent_dids(scope, name)
            page, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            return CallToolResult(
                content=[TextContent(type="text", text="No parent DIDs found.")],
                structured_content=RucioListParentDidsResult(
                    did=did, parents=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = ["Use `rucio_get_did <scope:name>` to inspect any parent DID"]
        text = banner + format_list(page) + build_hints(hints)
        payload = RucioListParentDidsResult(
            hints=hints,
            did=did,
            parents=page,
            offset=offset,
            limit=limit,
            truncated=has_more,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )
