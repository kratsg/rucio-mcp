"""Tools for querying and managing Rucio replication rules."""

from __future__ import annotations

import datetime as dt  # noqa: TC003
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer  # noqa: TC002
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from rucio_mcp.tools._helpers import (
    DEFAULT_MAX_RULE_LIFETIME,
    DEFAULT_RULE_SETTINGS,
    RULE_LIST_KEYS,
    HintedResult,
    PagedResult,
    RuleSettings,
    build_hints,
    check_write_allowed,
    classify_error,
    error_result,
    format_dict,
    format_list,
    get_rucio_client,
    offload,
    paginate_iter,
    parse_did,
)

_RULE_INFO_KEYS = [
    "id",
    "state",
    "rse_expression",
    "account",
    "scope",
    "name",
    "copies",
    "bytes",
    "locks_ok_cnt",
    "locks_replicating_cnt",
    "locks_stuck_cnt",
    "error",
    "expires_at",
    "created_at",
    "updated_at",
]

_RULE_BYTE_KEYS = frozenset({"bytes"})


class RucioListDidRulesResult(PagedResult):
    """Structured result of ``rucio_list_did_rules``."""

    did: str
    rules: list[dict[str, Any]]


class RucioGetReplicationRuleResult(HintedResult):
    """Structured result of ``rucio_get_replication_rule``."""

    id: str | None = None
    state: str | None = None
    rse_expression: str | None = None
    account: str | None = None
    scope: str | None = None
    name: str | None = None
    copies: int | None = None
    bytes: int | None = None
    locks_ok_cnt: int | None = None
    locks_replicating_cnt: int | None = None
    locks_stuck_cnt: int | None = None
    error: str | None = None
    expires_at: dt.datetime | None = None
    created_at: dt.datetime | None = None
    updated_at: dt.datetime | None = None


class RucioListRuleHistoryResult(PagedResult):
    """Structured result of ``rucio_list_rule_history``."""

    did: str
    history: list[dict[str, Any]]


class RucioListReplicationRulesResult(PagedResult):
    """Structured result of ``rucio_list_replication_rules``."""

    scope: str
    account: str
    rules: list[dict[str, Any]]


class RucioAddRuleResult(HintedResult):
    """Structured result of ``rucio_add_rule``."""

    dids: list[str]
    copies: int
    rse_expression: str
    rule_ids: list[str]


class RucioDeleteRuleResult(HintedResult):
    """Structured result of ``rucio_delete_rule``."""

    rule_id: str
    purge_replicas: bool
    deleted: bool


class RucioUpdateRuleResult(HintedResult):
    """Structured result of ``rucio_update_rule``."""

    rule_id: str
    updated_fields: dict[str, Any]
    updated: bool


class RucioReduceRuleResult(HintedResult):
    """Structured result of ``rucio_reduce_rule``."""

    rule_id: str
    copies: int
    new_rule_id: str


class RucioMoveRuleResult(HintedResult):
    """Structured result of ``rucio_move_rule``."""

    rule_id: str
    rse_expression: str
    new_rule_id: str


class RucioApproveRuleResult(HintedResult):
    """Structured result of ``rucio_approve_rule``."""

    rule_id: str
    approved: bool


class RucioDenyRuleResult(HintedResult):
    """Structured result of ``rucio_deny_rule``."""

    rule_id: str
    reason: str
    denied: bool


def register(
    mcp: MCPServer, *, read_only: bool, settings: RuleSettings = DEFAULT_RULE_SETTINGS
) -> None:
    """Register replication rule tools with the MCP server.

    With *read_only*, only the query tools are registered: ``--read-only``
    withholds the write tools from ``tools/list`` instead of listing tools it
    would always refuse. The approve/deny tools are admin operations and are
    registered only when ``settings.enable_admin_tools`` is set.
    """

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List DID replication rules",
            read_only_hint=True,
            open_world_hint=True,
        )
    )
    @offload
    def rucio_list_did_rules(
        did: str,
        limit: int = 100,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListDidRulesResult]:
        """List all replication rules for a DID.

        Shows each rule's ID, state, RSE expression, account, copies requested,
        and expiry. Use this to understand where data is being replicated and
        whether rules are OK, REPLICATING, STUCK, or SUSPENDED.

        Args:
            did: The data identifier in ``scope:name`` format.
            limit: Maximum number of rules to return (default 100).
            offset: Number of rules to skip for pagination.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_did_rules(scope, name)
            results, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not results:
            return CallToolResult(
                content=[TextContent(type="text", text="No replication rules found.")],
                structured_content=RucioListDidRulesResult(
                    did=did, rules=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = [
            "Use `rucio_get_replication_rule <rule_id>` to see full details of a specific rule"
        ]
        text = (
            banner
            + format_list(
                results, include_keys=RULE_LIST_KEYS, byte_keys=_RULE_BYTE_KEYS
            )
            + build_hints(hints)
        )
        payload = RucioListDidRulesResult(
            hints=hints,
            did=did,
            rules=results,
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
            title="Show replication rule details",
            read_only_hint=True,
            open_world_hint=True,
        )
    )
    @offload
    def rucio_get_replication_rule(
        rule_id: str,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioGetReplicationRuleResult]:
        """Show detailed information about a specific replication rule.

        Returns the full rule record including state, RSE expression, account,
        locks OK/REPLICATING/STUCK counts, error message (if any), and dates.

        Args:
            rule_id: The replication rule UUID
                (e.g. ``a1b2c3d4-e5f6-...``).
        """
        client = get_rucio_client(ctx)
        try:
            result = client.get_replication_rule(rule_id)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        state = result.get("state", "")
        did = f"{result.get('scope', '')}:{result.get('name', '')}"
        if state == "STUCK":
            hints = [
                (
                    "Rule is STUCK. Check if the destination RSE has capacity: "
                    f"`rucio_get_rse_usage {result.get('rse_expression', '<rse>')}`"
                ),
                "Check the `error` field above for the specific failure reason",
            ]
        elif state == "REPLICATING":
            hints = [
                f"Rule is still transferring. Check again with `rucio_get_replication_rule {rule_id}`",
                f"Use `rucio_list_dataset_replicas {did}` to see per-RSE progress",
            ]
        elif state == "OK":
            hints = [
                f"Rule is complete. Use `rucio_list_dataset_replicas {did}` to verify replicas",
            ]
        else:
            hints = [f"Use `rucio_list_did_rules {did}` to see all rules for this DID"]

        text = format_dict(
            result, include_keys=_RULE_INFO_KEYS, byte_keys=_RULE_BYTE_KEYS
        ) + build_hints(hints)
        payload = RucioGetReplicationRuleResult(
            hints=hints, **{k: result.get(k) for k in _RULE_INFO_KEYS}
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Show replication rule history",
            read_only_hint=True,
            open_world_hint=True,
        )
    )
    @offload
    def rucio_list_rule_history(
        did: str,
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListRuleHistoryResult]:
        """Show the full state history of all replication rules for a DID.

        Returns a chronological list of rule state transitions (OK, REPLICATING,
        STUCK, SUSPENDED, WAITING_APPROVAL, INJECT). Useful for auditing why
        a dataset ended up in its current replication state.

        Args:
            did: The data identifier in ``scope:name`` format.
            limit: Maximum number of history entries to return (default 50).
            offset: Number of entries to skip for pagination.
        """
        try:
            scope, name = parse_did(did)
        except ValueError as exc:
            return error_result(str(exc))

        client = get_rucio_client(ctx)
        try:
            it = client.list_replication_rule_full_history(scope, name)
            page, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not page:
            return CallToolResult(
                content=[TextContent(type="text", text="No rule history found.")],
                structured_content=RucioListRuleHistoryResult(
                    did=did, history=[], offset=offset, limit=limit, truncated=False
                ).model_dump(mode="json"),
            )

        hints = [
            f"Use `rucio_list_did_rules {did}` to see the current active rules for this DID"
        ]
        text = banner + format_list(page) + build_hints(hints)
        payload = RucioListRuleHistoryResult(
            hints=hints,
            did=did,
            history=page,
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
            title="List replication rules", read_only_hint=True, open_world_hint=True
        )
    )
    @offload
    def rucio_list_replication_rules(
        scope: str = "",
        account: str = "",
        limit: int = 50,
        offset: int = 0,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioListReplicationRulesResult]:
        """List replication rules across all DIDs, optionally filtered.

        Unlike ``rucio_list_did_rules`` (which lists rules for a specific DID),
        this tool queries rules globally and can filter by scope or account.
        Useful for finding all rules owned by an account, or all rules for a
        given scope.

        Args:
            scope: Restrict to rules for DIDs in this scope
                (e.g. ``mc20_13TeV``). Omit to match all scopes.
            account: Restrict to rules owned by this account
                (e.g. ``gstark``). Omit to match all accounts.
            limit: Maximum number of rules to return (default 50).
            offset: Number of rules to skip for pagination.
        """
        filters: dict[str, Any] = {}
        if scope:
            filters["scope"] = scope
        if account:
            filters["account"] = account

        client = get_rucio_client(ctx)
        try:
            it = client.list_replication_rules(filters=filters)
            results, banner, has_more = paginate_iter(it, limit=limit, offset=offset)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        if not results:
            return CallToolResult(
                content=[TextContent(type="text", text="No replication rules found.")],
                structured_content=RucioListReplicationRulesResult(
                    scope=scope,
                    account=account,
                    rules=[],
                    offset=offset,
                    limit=limit,
                    truncated=False,
                ).model_dump(mode="json"),
            )

        hints = [
            "Use `rucio_get_replication_rule <rule_id>` to see full details of a specific rule"
        ]
        text = (
            banner
            + format_list(
                results, include_keys=RULE_LIST_KEYS, byte_keys=_RULE_BYTE_KEYS
            )
            + build_hints(hints)
        )
        payload = RucioListReplicationRulesResult(
            hints=hints,
            scope=scope,
            account=account,
            rules=results,
            offset=offset,
            limit=limit,
            truncated=has_more,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )

    # Every tool below this point modifies Rucio state.
    if read_only:
        return

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Create replication rule",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_add_rule(
        dids: str,
        copies: int,
        rse_expression: str,
        lifetime: int | None = None,
        grouping: str = "DATASET",
        locked: bool = False,
        source_replica_expression: str = "",
        notify: str = "N",
        activity: str = "",
        comment: str = "",
        ask_approval: bool = False,
        asynchronous: bool = False,
        delay_injection: int = 0,
        weight: str = "",
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioAddRuleResult]:
        """Create a new replication rule to copy data to an RSE.

        Submits a replication rule that instructs Rucio to ensure ``copies``
        copies of each DID exist at RSEs matching ``rse_expression``. Returns
        the new rule ID(s). The rule is owned by the authenticated account.

        Args:
            dids: One or more space-separated DIDs in ``scope:name`` format.
            copies: Number of copies to create at matching RSEs. The server
                caps this (default maximum 2); larger requests are rejected.
            rse_expression: Boolean RSE expression for the destination.
                Examples: ``CERN-PROD_DATADISK``, ``tier=1&country=US``.
            lifetime: Rule lifetime in seconds. Defaults to 30 days
                (2592000). The server caps this (default maximum 30 days);
                0 (no expiry) and values above the cap are rejected.
            grouping: How to group files: ``DATASET`` (default), ``ALL``,
                or ``NONE``.
            locked: If True, the rule cannot be deleted.
            source_replica_expression: RSE expression for preferred source
                replicas during transfer.
            notify: Notification strategy: ``N`` (none), ``Y`` (yes),
                ``C`` (on close).
            activity: Transfer activity label (e.g. ``User``,
                ``Data Consolidation``).
            comment: Free-text comment attached to the rule.
            ask_approval: If True, submit the rule for admin approval rather
                than creating it immediately.
            asynchronous: If True, create the rule asynchronously.
            delay_injection: Seconds to wait before applying the rule (implies
                asynchronous).
            weight: RSE weight attribute to use for replica selection.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        rule_settings = ctx.request_context.lifespan_context["rule_settings"]
        if rule_settings.max_copies and copies > rule_settings.max_copies:
            return error_result(
                f"Error: copies={copies} exceeds the server limit of "
                f"{rule_settings.max_copies} (--max-rule-copies)."
            )
        if lifetime is None:
            lifetime = DEFAULT_MAX_RULE_LIFETIME
            if rule_settings.max_lifetime:
                lifetime = min(lifetime, rule_settings.max_lifetime)
        elif rule_settings.max_lifetime and not (
            0 < lifetime <= rule_settings.max_lifetime
        ):
            return error_result(
                f"Error: lifetime={lifetime} is outside the allowed range of "
                f"1 to {rule_settings.max_lifetime} seconds "
                "(--max-rule-lifetime); rules cannot be permanent."
            )

        did_list = dids.split()
        parsed = []
        for did in did_list:
            try:
                scope, name = parse_did(did)
            except ValueError as exc:
                return error_result(str(exc))
            parsed.append({"scope": scope, "name": name})

        kwargs: dict[str, Any] = {"grouping": grouping, "notify": notify}
        if lifetime:
            kwargs["lifetime"] = lifetime
        if locked:
            kwargs["locked"] = locked
        if source_replica_expression:
            kwargs["source_replica_expression"] = source_replica_expression
        if activity:
            kwargs["activity"] = activity
        if comment:
            kwargs["comment"] = comment
        if ask_approval:
            kwargs["ask_approval"] = ask_approval
        if asynchronous:
            kwargs["asynchronous"] = asynchronous
        if delay_injection:
            kwargs["delay_injection"] = delay_injection
        if weight:
            kwargs["weight"] = weight

        client = get_rucio_client(ctx)
        try:
            rule_ids = client.add_replication_rule(
                parsed, copies, rse_expression, **kwargs
            )
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        rule_list = "\n".join(f"- `{rid}`" for rid in rule_ids)
        hints = [
            f"Use `rucio_get_replication_rule {rule_ids[0]}` to check rule status"
            if rule_ids
            else "Use `rucio_list_replication_rules` to find your rules"
        ]
        text = "**Created rule(s):**\n" + rule_list + build_hints(hints)
        payload = RucioAddRuleResult(
            hints=hints,
            dids=did_list,
            copies=copies,
            rse_expression=rse_expression,
            rule_ids=list(rule_ids),
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Delete replication rule",
            read_only_hint=False,
            destructive_hint=True,
        )
    )
    @offload
    def rucio_delete_rule(
        rule_id: str,
        purge_replicas: bool = False,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioDeleteRuleResult]:
        """Delete a replication rule.

        Removing a rule may cause replicas to be garbage-collected if no other
        rule protects them.

        Args:
            rule_id: The replication rule UUID to delete.
            purge_replicas: If True, immediately remove the replicas covered
                by this rule rather than waiting for the reaper. Disabled
                unless the operator enabled it; requests with True are
                rejected otherwise.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err
        if (
            purge_replicas
            and not ctx.request_context.lifespan_context[
                "rule_settings"
            ].allow_purge_replicas
        ):
            return error_result(
                "Error: purge_replicas is disabled on this server "
                "(--allow-purge-replicas). Retry without purge_replicas; "
                "the reaper removes replicas once no rule protects them."
            )

        client = get_rucio_client(ctx)
        try:
            client.delete_replication_rule(rule_id, purge_replicas=purge_replicas)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = ["Use `rucio_list_did_rules <scope:name>` to verify the rule is gone"]
        payload = RucioDeleteRuleResult(
            hints=hints, rule_id=rule_id, purge_replicas=purge_replicas, deleted=True
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=f"Rule {rule_id} deleted." + build_hints(hints)
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Update replication rule",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_update_rule(
        rule_id: str,
        lifetime: int = 0,
        locked: bool | None = None,
        comment: str | None = None,
        activity: str | None = None,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioUpdateRuleResult]:
        """Update mutable fields on an existing replication rule.

        Only the fields you provide are changed; omitted fields are left as-is.
        Pass ``lifetime=0`` to leave the lifetime unchanged.

        Args:
            rule_id: The replication rule UUID to update.
            lifetime: New lifetime in seconds from now. 0 means no change.
                Capped by the server (default maximum 30 days); larger values
                are rejected.
            locked: Set the locked flag (True = cannot be deleted, False =
                unlock). Omit to leave unchanged.
            comment: Replace the rule's comment. Omit to leave unchanged.
            activity: Replace the transfer activity label. Omit to leave
                unchanged.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        max_lifetime = ctx.request_context.lifespan_context[
            "rule_settings"
        ].max_lifetime
        if max_lifetime and (lifetime < 0 or lifetime > max_lifetime):
            return error_result(
                f"Error: lifetime={lifetime} is outside the allowed range of "
                f"1 to {max_lifetime} seconds (--max-rule-lifetime)."
            )

        options: dict[str, Any] = {}
        if lifetime:
            options["lifetime"] = lifetime
        if locked is not None:
            options["locked"] = locked
        if comment is not None:
            options["comment"] = comment
        if activity is not None:
            options["activity"] = activity

        if not options:
            return error_result(
                "Error: no fields to update. Provide at least one of "
                "lifetime, locked, comment, or activity."
            )

        client = get_rucio_client(ctx)
        try:
            client.update_replication_rule(rule_id, options)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [f"Use `rucio_get_replication_rule {rule_id}` to verify the change"]
        payload = RucioUpdateRuleResult(
            hints=hints, rule_id=rule_id, updated_fields=options, updated=True
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=f"Rule {rule_id} updated." + build_hints(hints)
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Reduce replication rule copies",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_reduce_rule(
        rule_id: str,
        copies: int,
        exclude_expression: str = "",
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioReduceRuleResult]:
        """Reduce the number of copies in a replication rule.

        Rucio will remove replicas from RSEs to reach the new copy count,
        respecting any exclusion expression. Returns the ID of the replacement
        rule.

        Args:
            rule_id: The replication rule UUID to reduce.
            copies: New (lower) number of copies.
            exclude_expression: RSE expression for sites that must not lose
                replicas during the reduction.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        client = get_rucio_client(ctx)
        try:
            new_rule_id = client.reduce_replication_rule(
                rule_id, copies, exclude_expression=exclude_expression or None
            )
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [
            f"Use `rucio_get_replication_rule {new_rule_id}` to check the new rule status"
        ]
        payload = RucioReduceRuleResult(
            hints=hints, rule_id=rule_id, copies=copies, new_rule_id=new_rule_id
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=f"Rule reduced. New rule ID: {new_rule_id}"
                    + build_hints(hints),
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Move replication rule",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_move_rule(
        rule_id: str,
        rse_expression: str,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioMoveRuleResult]:
        """Move a replication rule to a different RSE expression.

        Creates a new rule at the target RSE expression and removes the
        original once transfers complete. Returns the new rule ID.

        Args:
            rule_id: The replication rule UUID to move.
            rse_expression: RSE expression for the new destination.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        client = get_rucio_client(ctx)
        try:
            new_rule_id = client.move_replication_rule(
                rule_id, rse_expression, override={}
            )
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [
            f"Use `rucio_get_replication_rule {new_rule_id}` to check the new rule status"
        ]
        payload = RucioMoveRuleResult(
            hints=hints,
            rule_id=rule_id,
            rse_expression=rse_expression,
            new_rule_id=new_rule_id,
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=f"Rule moved. New rule ID: {new_rule_id}" + build_hints(hints),
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    # The tools below are admin operations, a separate capability from the
    # user-level writes above.
    if not settings.enable_admin_tools:
        return

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Approve replication rule",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_approve_rule(
        rule_id: str,
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioApproveRuleResult]:
        """Approve a replication rule that is waiting for approval.

        Only account managers and admins can approve rules. The rule must be
        in WAITING_APPROVAL state.

        Args:
            rule_id: The replication rule UUID to approve.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        client = get_rucio_client(ctx)
        try:
            client.approve_replication_rule(rule_id)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [
            f"Use `rucio_get_replication_rule {rule_id}` to see updated rule status"
        ]
        payload = RucioApproveRuleResult(hints=hints, rule_id=rule_id, approved=True)
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=f"Rule {rule_id} approved." + build_hints(hints)
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Deny replication rule",
            read_only_hint=False,
        )
    )
    @offload
    def rucio_deny_rule(
        rule_id: str,
        reason: str = "",
        *,
        ctx: Context[Any, Any],
    ) -> Annotated[CallToolResult, RucioDenyRuleResult]:
        """Deny a replication rule that is waiting for approval.

        Args:
            rule_id: The replication rule UUID to deny.
            reason: Optional reason for the denial, shown to the requester.
        """
        if err := check_write_allowed(ctx.request_context.lifespan_context):
            return err

        client = get_rucio_client(ctx)
        try:
            client.deny_replication_rule(rule_id, reason=reason or None)
        except Exception as exc:  # noqa: BLE001
            return classify_error(exc)

        hints = [
            f"Use `rucio_get_replication_rule {rule_id}` to see updated rule status"
        ]
        payload = RucioDenyRuleResult(
            hints=hints, rule_id=rule_id, reason=reason, denied=True
        )
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=f"Rule {rule_id} denied." + build_hints(hints)
                )
            ],
            structured_content=payload.model_dump(mode="json"),
        )
