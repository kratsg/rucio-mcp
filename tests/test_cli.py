"""Tests for the CLI argument parsing."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from rucio_mcp.cli import main
from rucio_mcp.presets import PRESETS
from rucio_mcp.tools._helpers import RuleSettings


class TestCLIServe:
    def test_serve_calls_run(self) -> None:
        with (
            patch("rucio_mcp.server.Client"),
            patch("rucio_mcp.server._InstrumentedFastMCP") as mock_mcp_cls,
            patch("rucio_mcp.server._preflight_check"),
            patch("sys.argv", ["rucio-mcp", "serve"]),
        ):
            mock_mcp_cls.return_value = MagicMock()
            main()
        mock_mcp_cls.assert_called_once()

    def test_read_only_flag_passed_to_lifespan(self) -> None:
        """--read-only must end up as read_only=True in the lifespan context."""
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve", "--read-only"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["read_only"] is True

    def test_default_is_not_read_only(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["read_only"] is False

    def _serve_kwargs(self, argv: list[str], env: dict[str, str] | None = None):
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch.dict("os.environ", env or {}),
            patch("sys.argv", ["rucio-mcp", "serve", *argv]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()
        return captured

    def test_rule_settings_defaults_are_conservative(self) -> None:
        settings = self._serve_kwargs([])["rule_settings"]
        assert settings == RuleSettings(
            max_copies=2,
            max_lifetime=2592000,
            allow_purge_replicas=False,
            enable_admin_tools=False,
        )

    def test_rule_settings_flags(self) -> None:
        settings = self._serve_kwargs(
            [
                "--max-rule-copies",
                "4",
                "--max-rule-lifetime",
                "0",
                "--allow-purge-replicas",
                "--enable-admin-tools",
            ]
        )["rule_settings"]
        assert settings == RuleSettings(
            max_copies=4,
            max_lifetime=0,
            allow_purge_replicas=True,
            enable_admin_tools=True,
        )

    def test_rule_settings_from_env(self) -> None:
        settings = self._serve_kwargs(
            [],
            env={
                "RUCIO_MCP_MAX_RULE_COPIES": "3",
                "RUCIO_MCP_MAX_RULE_LIFETIME": "86400",
                "RUCIO_MCP_ALLOW_PURGE_REPLICAS": "true",
                "RUCIO_MCP_ENABLE_ADMIN_TOOLS": "1",
            },
        )["rule_settings"]
        assert settings == RuleSettings(
            max_copies=3,
            max_lifetime=86400,
            allow_purge_replicas=True,
            enable_admin_tools=True,
        )

    def test_transport_defaults_to_stdio(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["transport"] == "stdio"

    def test_site_defaults_to_escape(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["sites"] == ["escape"]

    def test_http_transport_args_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                [
                    "rucio-mcp",
                    "serve",
                    "--transport",
                    "http",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "8001",
                    "--site",
                    "escape",
                    "--resource-url",
                    "http://localhost:8001",
                ],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["transport"] == "http"
        assert captured["host"] == "0.0.0.0"
        assert captured["port"] == 8001
        assert captured["sites"] == ["escape"]
        assert captured["resource_url"] == "http://localhost:8001"

    def test_auth_type_flag_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve", "--auth-type", "oidc"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["auth_type"] == "oidc"

    def test_auth_type_defaults_to_none(self) -> None:
        """Unset --auth-type must forward None so env/cfg fallback in _preflight_check works."""
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["auth_type"] is None

    def test_env_auth_type_survives_when_flag_not_passed(self, tmp_path) -> None:
        """RUCIO_AUTH_TYPE from the env must survive an end-to-end stdio serve()
        when --auth-type is not passed (regression: CLI default forced oidc)."""
        cfg = tmp_path / "rucio.cfg"
        cfg.touch()
        with (
            patch.dict("os.environ", {"RUCIO_AUTH_TYPE": "x509_proxy"}, clear=True),
            patch("sys.argv", ["rucio-mcp", "serve", "--rucio-cfg", str(cfg)]),
            patch("rucio_mcp.server._make_stdio_mcp") as mock_mcp,
        ):
            mock_mcp.return_value = MagicMock()
            main()
            assert os.environ["RUCIO_AUTH_TYPE"] == "x509_proxy"

    def test_metrics_port_defaults_to_9001(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["metrics_port"] == 9001

    def test_metrics_port_flag_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                ["rucio-mcp", "serve", "--metrics-port", "9090"],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["metrics_port"] == 9090

    def test_max_concurrency_defaults_to_16(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["max_concurrency"] == 16

    def test_max_concurrency_flag_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve", "--max-concurrency", "4"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["max_concurrency"] == 4

    def test_multiple_sites_for_http_mode(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                [
                    "rucio-mcp",
                    "serve",
                    "--transport",
                    "http",
                    "--site",
                    "escape",
                    "--site",
                    "atlas",
                    "--resource-url",
                    "http://localhost:8000",
                ],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["sites"] == ["escape", "atlas"]

    def test_forwarded_allow_ips_defaults_to_loopback(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["forwarded_allow_ips"] == "127.0.0.1"

    def test_forwarded_allow_ips_flag_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                ["rucio-mcp", "serve", "--forwarded-allow-ips", "172.16.140.142"],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["forwarded_allow_ips"] == "172.16.140.142"

    def test_forwarded_allow_ips_wildcard_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "serve", "--forwarded-allow-ips", "*"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["forwarded_allow_ips"] == "*"

    def test_auth_type_rejects_invalid_value(self) -> None:
        """--auth-type must reject values not in the allowed choices."""
        with (
            patch("sys.argv", ["rucio-mcp", "serve", "--auth-type", "bad_value"]),
            pytest.raises(SystemExit) as exc_info,
        ):
            main()
        assert exc_info.value.code != 0

    def test_atlas_x509_preset_removed(self) -> None:
        """atlas-x509 must not exist as a preset after the auth-type refactor."""
        assert "atlas-x509" not in PRESETS

    def test_cms_x509_preset_removed(self) -> None:
        """cms-x509 must not exist as a preset after the auth-type refactor."""
        assert "cms-x509" not in PRESETS

    def test_shared_secret_flag_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                ["rucio-mcp", "serve", "--shared-secret", "s3cr3t"],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["shared_secret"] == "s3cr3t"

    def test_shared_secret_env_fallback(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch.dict("os.environ", {"RUCIO_MCP_SHARED_SECRET": "from-env"}),
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["shared_secret"] == "from-env"

    def test_shared_secret_defaults_to_none(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["shared_secret"] is None

    def test_broker_flags_forwarded_to_serve(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch(
                "sys.argv",
                [
                    "rucio-mcp",
                    "serve",
                    "--transport",
                    "http",
                    "--broker-url",
                    "https://broker.example.com",
                    "--broker-jwks-url",
                    "https://broker.example.com/keys",
                    "--broker-issuer",
                    "https://broker.example.com",
                    "--broker-audience",
                    "rucio-mcp-atlas",
                ],
            ),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["broker_url"] == "https://broker.example.com"
        assert captured["broker_jwks_url"] == "https://broker.example.com/keys"
        assert captured["broker_issuer"] == "https://broker.example.com"
        assert captured["broker_audience"] == "rucio-mcp-atlas"

    def test_broker_flags_default_to_none(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["broker_url"] is None
        assert captured["broker_jwks_url"] is None
        assert captured["broker_issuer"] is None
        assert captured["broker_audience"] == "rucio"

    def test_broker_env_fallbacks(self) -> None:
        captured: dict[str, object] = {}

        def fake_serve(**kwargs: object) -> None:
            captured.update(kwargs)

        env = {
            "RUCIO_MCP_BROKER_URL": "https://broker.from-env",
            "RUCIO_MCP_BROKER_JWKS_URL": "https://broker.from-env/keys",
            "RUCIO_MCP_BROKER_ISSUER": "https://issuer.from-env",
            "RUCIO_MCP_BROKER_AUDIENCE": "aud-from-env",
        }
        with (
            patch.dict("os.environ", env),
            patch("sys.argv", ["rucio-mcp", "serve"]),
            patch("rucio_mcp.cli.serve", fake_serve),
        ):
            main()

        assert captured["broker_url"] == "https://broker.from-env"
        assert captured["broker_jwks_url"] == "https://broker.from-env/keys"
        assert captured["broker_issuer"] == "https://issuer.from-env"
        assert captured["broker_audience"] == "aud-from-env"


class TestCLIPing:
    def test_ping_dispatches(self) -> None:
        captured: dict[str, object] = {}

        def fake_ping(**kwargs: object) -> None:
            captured["called"] = True
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "ping"]),
            patch("rucio_mcp.cli.ping_server", fake_ping),
        ):
            main()

        assert captured.get("called") is True

    def test_ping_site_defaults_to_escape(self) -> None:
        captured: dict[str, object] = {}

        def fake_ping(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "ping"]),
            patch("rucio_mcp.cli.ping_server", fake_ping),
        ):
            main()

        assert captured["site"] == "escape"
        assert captured["rucio_cfg"] is None

    def test_ping_site_flag_forwarded(self) -> None:
        """`ping --site atlas` must ping the atlas preset, not the escape default."""
        captured: dict[str, object] = {}

        def fake_ping(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "ping", "--site", "atlas"]),
            patch("rucio_mcp.cli.ping_server", fake_ping),
        ):
            main()

        assert captured["site"] == "atlas"

    def test_ping_rucio_cfg_flag_forwarded(self) -> None:
        captured: dict[str, object] = {}

        def fake_ping(**kwargs: object) -> None:
            captured.update(kwargs)

        with (
            patch("sys.argv", ["rucio-mcp", "ping", "--rucio-cfg", "/tmp/my.cfg"]),
            patch("rucio_mcp.cli.ping_server", fake_ping),
        ):
            main()

        assert str(captured["rucio_cfg"]) == "/tmp/my.cfg"
