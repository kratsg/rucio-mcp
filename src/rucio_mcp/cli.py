"""Command-line interface for rucio-mcp."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from rucio_mcp.server import ping_server, serve
from rucio_mcp.tools._helpers import (
    DEFAULT_MAX_RULE_COPIES,
    DEFAULT_MAX_RULE_LIFETIME,
    RuleSettings,
)


def _env_flag(name: str) -> bool:
    """Return whether the environment variable *name* is set to a true value."""
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    """Entry point for the rucio-mcp command."""
    parser = argparse.ArgumentParser(
        prog="rucio-mcp",
        description="MCP Server for Rucio data management",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    serve_parser = subparsers.add_parser(
        "serve",
        help="Start the MCP server",
    )
    serve_parser.add_argument(
        "--read-only",
        action="store_true",
        default=False,
        help="Disable all write operations (add/delete/update rules, etc.)",
    )
    serve_parser.add_argument(
        "--max-rule-copies",
        type=int,
        default=int(
            os.environ.get("RUCIO_MCP_MAX_RULE_COPIES", DEFAULT_MAX_RULE_COPIES)
        ),
        metavar="N",
        help=(
            "Largest number of copies rucio_add_rule accepts; 0 disables the cap "
            f"(env: RUCIO_MCP_MAX_RULE_COPIES; default: {DEFAULT_MAX_RULE_COPIES})."
        ),
    )
    serve_parser.add_argument(
        "--max-rule-lifetime",
        type=int,
        default=int(
            os.environ.get("RUCIO_MCP_MAX_RULE_LIFETIME", DEFAULT_MAX_RULE_LIFETIME)
        ),
        metavar="SECONDS",
        help=(
            "Largest rule lifetime in seconds rucio_add_rule accepts, and the "
            "lifetime used when none is given. 0 disables the cap and permits "
            "rules that never expire "
            f"(env: RUCIO_MCP_MAX_RULE_LIFETIME; default: {DEFAULT_MAX_RULE_LIFETIME}, "
            "30 days)."
        ),
    )
    serve_parser.add_argument(
        "--allow-purge-replicas",
        action="store_true",
        default=_env_flag("RUCIO_MCP_ALLOW_PURGE_REPLICAS"),
        help=(
            "Let rucio_delete_rule purge replicas immediately "
            "(env: RUCIO_MCP_ALLOW_PURGE_REPLICAS)."
        ),
    )
    serve_parser.add_argument(
        "--enable-admin-tools",
        action="store_true",
        default=_env_flag("RUCIO_MCP_ENABLE_ADMIN_TOOLS"),
        help=(
            "Expose the admin rule tools rucio_approve_rule and rucio_deny_rule "
            "(env: RUCIO_MCP_ENABLE_ADMIN_TOOLS)."
        ),
    )
    serve_parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="Transport to use (default: stdio).",
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind to for HTTP transport (default: 127.0.0.1).",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind to for HTTP transport (default: 8000).",
    )
    serve_parser.add_argument(
        "--metrics-port",
        type=int,
        default=9001,
        help="Port for the Prometheus /metrics endpoint (HTTP transport, default: 9001).",
    )
    serve_parser.add_argument(
        "--max-concurrency",
        type=int,
        default=int(os.environ.get("RUCIO_MCP_MAX_CONCURRENCY", "16")),
        help=(
            "Maximum number of tool calls talking to Rucio at once "
            "(env: RUCIO_MCP_MAX_CONCURRENCY; default: 16)."
        ),
    )
    serve_parser.add_argument(
        "--site",
        action="append",
        dest="sites",
        metavar="SITE",
        default=None,
        help=(
            "Site preset to use (e.g. atlas, cms, dune, escape, belleii). "
            "May be repeated for HTTP transport to mount multiple sites. "
            "Defaults to escape. Use --auth-type x509 for x509 proxy auth."
        ),
    )
    serve_parser.add_argument(
        "--auth-type",
        default=None,
        choices=("oidc", "x509", "x509_proxy", "userpass", "gss"),
        help=(
            "Override authentication method for stdio transport. "
            "Use 'x509' as a friendly alias for 'x509_proxy'. "
            "When unset, falls back to RUCIO_AUTH_TYPE, then the cfg file, then oidc. "
            "Ignored in HTTP mode (HTTP mode always uses OIDC via the OAuth bridge). "
            "Note: 'x509' is the rucio cert-based method; "
            "use 'x509_proxy' or the 'x509' alias for VOMS proxy auth."
        ),
    )
    serve_parser.add_argument(
        "--resource-url",
        default=os.environ.get("RUCIO_MCP_RESOURCE_URL"),
        help="Public URL of this MCP server. Required for HTTP transport.",
    )
    serve_parser.add_argument(
        "--shared-secret",
        default=os.environ.get("RUCIO_MCP_SHARED_SECRET"),
        help=(
            "Enable shared-secret HTTP mode: serve a single pre-authenticated "
            "rucio client (built from env, e.g. x509) behind a server-wide static "
            "bearer. HTTP requests must carry 'Authorization: Bearer <secret>'. "
            "Bypasses the OIDC OAuth bridge. Requires --transport http. "
            "Can also be set via RUCIO_MCP_SHARED_SECRET."
        ),
    )
    serve_parser.add_argument(
        "--broker-url",
        default=os.environ.get("RUCIO_MCP_BROKER_URL"),
        help=(
            "Enable broker HTTP mode: verify AF-credential-broker-issued JWTs "
            "and redeem the caller's VOMS proxy per tool call. Value is the "
            "broker base URL. Requires --transport http and a single --site. "
            "Mutually exclusive with --shared-secret. "
            "Can also be set via RUCIO_MCP_BROKER_URL."
        ),
    )
    serve_parser.add_argument(
        "--broker-jwks-url",
        default=os.environ.get("RUCIO_MCP_BROKER_JWKS_URL"),
        help=(
            "JWKS URL for verifying broker-issued JWTs "
            "(env: RUCIO_MCP_BROKER_JWKS_URL; "
            "default: BROKER_URL/.well-known/jwks.json)."
        ),
    )
    serve_parser.add_argument(
        "--broker-issuer",
        default=os.environ.get("RUCIO_MCP_BROKER_ISSUER"),
        help=(
            "Expected iss claim of broker-issued JWTs "
            "(env: RUCIO_MCP_BROKER_ISSUER; default: BROKER_URL)."
        ),
    )
    serve_parser.add_argument(
        "--broker-audience",
        default=os.environ.get("RUCIO_MCP_BROKER_AUDIENCE", "rucio"),
        help=(
            "Expected aud claim of broker-issued JWTs "
            "(env: RUCIO_MCP_BROKER_AUDIENCE; default: rucio)."
        ),
    )
    serve_parser.add_argument(
        "--rucio-cfg",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "Path to a custom rucio.cfg. "
            "For HTTP transport with a single --site, applies to that site only."
        ),
    )
    serve_parser.add_argument(
        "--poll-timeout",
        type=float,
        default=180.0,
        metavar="SECONDS",
        help=(
            "Maximum seconds to wait for the user to complete OIDC login "
            "(HTTP transport only, default: 180)."
        ),
    )
    serve_parser.add_argument(
        "--forwarded-allow-ips",
        default="127.0.0.1",
        metavar="IPS",
        help=(
            "Comma-separated list of IP addresses (or '*' for all) whose "
            "X-Forwarded-For headers are trusted when running behind a reverse proxy "
            "(HTTP transport only, default: 127.0.0.1)."
        ),
    )
    serve_parser.add_argument(
        "--log-level",
        default="info",
        choices=("debug", "info", "warning", "error"),
        metavar="LEVEL",
        help="Logging verbosity (default: info). Use 'debug' to trace auth flow.",
    )

    ping_parser = subparsers.add_parser(
        "ping",
        help="Check connectivity to the Rucio server.",
    )
    ping_parser.add_argument(
        "--site",
        default="escape",
        metavar="SITE",
        help="Site preset to ping (e.g. atlas, cms, dune, escape). Defaults to escape.",
    )
    ping_parser.add_argument(
        "--rucio-cfg",
        type=Path,
        default=None,
        metavar="PATH",
        help="Path to a custom rucio.cfg (overrides the --site preset).",
    )

    args = parser.parse_args()

    if args.command == "serve":
        logging.basicConfig(
            level=getattr(logging, args.log_level.upper()),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        sites = args.sites or ["escape"]
        serve(
            read_only=args.read_only,
            transport=args.transport,
            host=args.host,
            port=args.port,
            metrics_port=args.metrics_port,
            max_concurrency=args.max_concurrency,
            sites=sites,
            resource_url=args.resource_url,
            shared_secret=args.shared_secret,
            broker_url=args.broker_url,
            broker_jwks_url=args.broker_jwks_url,
            broker_issuer=args.broker_issuer,
            broker_audience=args.broker_audience,
            rucio_cfg=args.rucio_cfg,
            auth_type=args.auth_type,
            poll_timeout=args.poll_timeout,
            forwarded_allow_ips=args.forwarded_allow_ips,
            log_level=args.log_level,
            rule_settings=RuleSettings(
                max_copies=args.max_rule_copies,
                max_lifetime=args.max_rule_lifetime,
                allow_purge_replicas=args.allow_purge_replicas,
                enable_admin_tools=args.enable_admin_tools,
            ),
        )
    elif args.command == "ping":
        ping_server(site=args.site, rucio_cfg=args.rucio_cfg)
    else:
        parser.print_help()
        sys.exit(0)
