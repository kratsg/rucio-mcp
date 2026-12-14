"""Tests for the nomenclature loader."""

from __future__ import annotations

from rucio_mcp.nomenclature import load_nomenclature
from rucio_mcp.presets import PRESETS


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

    def test_escape_returns_nonempty_markdown(self) -> None:
        text = load_nomenclature("nomenclature/escape.md")
        assert text is not None
        assert len(text) > 100

    def test_escape_describes_eosc_federation_lake(self) -> None:
        text = load_nomenclature("nomenclature/escape.md")
        assert text is not None
        assert "EOSC" in text
        assert "CERN-EOS-DISK" in text
        assert "Experiment_Institute_Project" not in text

    def test_escape_is_flagged_as_unverified_draft(self) -> None:
        text = load_nomenclature("nomenclature/escape.md")
        assert text is not None
        assert "pending verification" in text

    def test_escape_preset_points_at_nomenclature_resource(self) -> None:
        assert PRESETS["escape"].nomenclature_resource == "nomenclature/escape.md"
