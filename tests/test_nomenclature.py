"""Tests for the nomenclature loader."""

from __future__ import annotations

from rucio_mcp.nomenclature import load_nomenclature


class TestLoadNomenclature:
    def test_returns_none_for_none_resource(self) -> None:
        assert load_nomenclature(None) is None

    def test_atlas_returns_nonempty_markdown(self) -> None:
        text = load_nomenclature("nomenclature/atlas.md")
        assert text is not None
        assert len(text) > 100

    def test_atlas_contains_daod_physlite(self) -> None:
        text = load_nomenclature("nomenclature/atlas.md")
        assert text is not None
        assert "DAOD_PHYSLITE" in text

    def test_atlas_contains_scope_name_format(self) -> None:
        text = load_nomenclature("nomenclature/atlas.md")
        assert text is not None
        assert "scope:name" in text

    def test_dune_returns_nonempty_markdown(self) -> None:
        text = load_nomenclature("nomenclature/dune.md")
        assert text is not None
        assert len(text) > 100

    def test_dune_contains_scope_name_format(self) -> None:
        text = load_nomenclature("nomenclature/dune.md")
        assert text is not None
        assert "scope:name" in text

    def test_dune_mentions_metacat(self) -> None:
        text = load_nomenclature("nomenclature/dune.md")
        assert text is not None
        assert "MetaCat" in text

    def test_dune_is_flagged_as_draft(self) -> None:
        text = load_nomenclature("nomenclature/dune.md")
        assert text is not None
        assert "community draft" in text.lower()

    def test_dune_has_sources_section(self) -> None:
        text = load_nomenclature("nomenclature/dune.md")
        assert text is not None
        assert "## Sources" in text
