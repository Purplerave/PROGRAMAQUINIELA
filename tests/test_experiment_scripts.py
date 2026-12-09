"""Pruebas de aislamiento de estado en scripts de experimento y fixtures."""

import csv

import pytest

from scripts.backtests import EXPERIMENTO_XG as experiment_xg
from scripts.datos import ACTUALIZAR_FIXTURES_LIGAF_DE_QUINIELISTA as fixtures_ligaf


def test_experiment_xg_restores_feature_columns_after_context(monkeypatch):
    def original():
        return ["base_feature"]
    monkeypatch.setattr(experiment_xg.motor, "feature_columns", original)

    with experiment_xg._feature_columns_with(["xg_feature"]):
        assert experiment_xg.motor.feature_columns() == ["base_feature", "xg_feature"]

    assert experiment_xg.motor.feature_columns is original


def test_experiment_xg_restores_feature_columns_if_backtest_raises(monkeypatch):
    def original():
        return ["base_feature"]
    monkeypatch.setattr(experiment_xg.motor, "feature_columns", original)

    with pytest.raises(RuntimeError, match="fallo de backtest"), experiment_xg._feature_columns_with(
        experiment_xg.XG_FEATURE_COLUMNS
    ):
        raise RuntimeError("fallo de backtest")

    assert experiment_xg.motor.feature_columns is original


def test_fixture_universe_is_returned_without_module_global(tmp_path, monkeypatch):
    monkeypatch.setattr(fixtures_ligaf, "ROOT", tmp_path)
    source = tmp_path / "DATOS/ligaf/ligaf_resultados_2324_dated.csv"
    source.parent.mkdir(parents=True)
    with source.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["local", "visitante"])
        writer.writeheader()
        writer.writerow({"local": "Badalona", "visitante": "Barcelona"})

    universe = fixtures_ligaf.cargar_universo()

    assert {"badalona", "barcelona"}.issubset(universe)
    assert fixtures_ligaf.es_candidata_ligaf("Badalona", "Barcelona", universe) == (True, 2)
    assert not hasattr(fixtures_ligaf, "_UNIVERSE")


def test_fixture_canoniza_nombres_ambiguos_con_universo_explicito():
    universe = fixtures_ligaf.cargar_universo()

    assert fixtures_ligaf.es_candidata_ligaf("Valencia CF", "Athletic Club", universe) == (True, 0)
