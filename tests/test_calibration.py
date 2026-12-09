"""Tests de métricas y rutas del calibrador vector scaling."""

import numpy as np
import pytest
from sklearn.metrics import log_loss

from scripts.motor import calibration
from scripts.motor.calibration import (
    EPS,
    VectorScalingCalibrator,
    _clip_probs,
    brier_multiclass,
    calibrate_vectorscaling,
    ece_by_confidence,
    evaluate_calibration,
)


def test_brier_multiclass_calcula_media_de_error_cuadratico_multiclase():
    y_true = np.array([0, 2])
    probs = np.array([[0.7, 0.2, 0.1], [0.2, 0.3, 0.5]])

    assert brier_multiclass(y_true, probs) == pytest.approx(0.26)


def test_ece_usa_intervalos_cerrados_a_derecha_y_omite_bins_vacios():
    # Confianzas 0.0, 0.5 y 1.0 cubren el primer límite, un límite interior
    # y el límite superior; las predicciones son todas correctas.
    probs = np.array([[1.0, 0.0, 0.0], [0.5, 0.5, 0.0], [0.0, 0.0, 1.0]])
    y_true = np.array([0, 1, 2])

    assert ece_by_confidence(y_true, probs, bins=2) == pytest.approx(1 / 6)
    assert ece_by_confidence(y_true, probs, bins=10) == pytest.approx(1 / 6)


def test_clip_probs_limita_extremos_sin_alterar_valores_internos():
    probs = np.array([[-1.0, 0.25, 2.0]])

    np.testing.assert_allclose(_clip_probs(probs), [[EPS, 0.25, 1.0 - EPS]])


def test_predict_y_transform_exigen_ajuste_previo():
    calibrator = VectorScalingCalibrator()

    with pytest.raises(RuntimeError, match="llama a fit"):
        calibrator.predict(np.array([[0.2, 0.3, 0.5]]))
    with pytest.raises(RuntimeError, match="llama a fit"):
        calibrator.transform(np.array([[0.2, 0.3, 0.5]]))


def test_fit_rechaza_menos_de_diez_muestras():
    calibrator = VectorScalingCalibrator()

    with pytest.raises(ValueError, match="Datos insuficientes para calibrar: 9"):
        calibrator.fit(np.full((9, 3), 1 / 3), np.zeros(9, dtype=int))


def _calibration_data():
    rng = np.random.default_rng(17)
    probs = rng.dirichlet([2.0, 1.5, 1.0], size=60)
    y_true = np.arange(60) % 3
    return probs, y_true


def test_fit_guarda_metricas_y_predict_devuelve_filas_normalizadas():
    probs, y_true = _calibration_data()
    calibrator = VectorScalingCalibrator(C=0.7, max_iter=250).fit(probs, y_true)

    assert calibrator.is_fitted
    assert calibrator.lr is not None
    assert calibrator.calibration_info["n_calibration"] == len(y_true)
    assert calibrator.calibration_info["C"] == 0.7
    assert calibrator.calibration_info["max_iter"] == 250
    for stage in ("pre", "post"):
        assert set(calibrator.calibration_info[stage]) == {"log_loss", "brier", "ece"}
        assert all(np.isfinite(value) for value in calibrator.calibration_info[stage].values())

    raw_with_extremes = np.vstack([probs[:2], [0.0, 0.5, 0.5]])
    calibrated = calibrator.predict(raw_with_extremes)
    assert calibrated.shape == raw_with_extremes.shape
    assert np.all(calibrated > 0.0)
    np.testing.assert_allclose(calibrated.sum(axis=1), 1.0)
    np.testing.assert_allclose(calibrator.transform(raw_with_extremes), calibrated)


def test_fit_con_una_sola_clase_deja_que_sklearn_reporte_error():
    probs = np.full((12, 3), 1 / 3)
    y_true = np.zeros(12, dtype=int)

    with pytest.raises(ValueError, match="at least 2 classes"):
        VectorScalingCalibrator().fit(probs, y_true)


def test_fit_convierte_fallo_de_metricas_previas_en_nan(monkeypatch):
    probs, y_true = _calibration_data()
    original_log_loss = calibration.log_loss
    calls = 0

    def fail_first_call(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError("métrica previa no disponible")
        return original_log_loss(*args, **kwargs)

    monkeypatch.setattr(calibration, "log_loss", fail_first_call)
    calibrator = VectorScalingCalibrator().fit(probs, y_true)

    assert np.isnan(calibrator.calibration_info["pre"]["log_loss"])
    assert np.isnan(calibrator.calibration_info["pre"]["brier"])
    assert np.isnan(calibrator.calibration_info["pre"]["ece"])
    assert np.isfinite(calibrator.calibration_info["post"]["log_loss"])


def test_fit_convierte_fallo_de_metricas_posteriores_en_nan(monkeypatch):
    probs, y_true = _calibration_data()
    original_log_loss = calibration.log_loss
    calls = 0

    def fail_second_call(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("métrica posterior no disponible")
        return original_log_loss(*args, **kwargs)

    monkeypatch.setattr(calibration, "log_loss", fail_second_call)
    calibrator = VectorScalingCalibrator().fit(probs, y_true)

    assert np.isfinite(calibrator.calibration_info["pre"]["log_loss"])
    assert np.isnan(calibrator.calibration_info["post"]["log_loss"])
    assert np.isnan(calibrator.calibration_info["post"]["brier"])
    assert np.isnan(calibrator.calibration_info["post"]["ece"])


def test_calibrate_vectorscaling_ajusta_y_aplica_a_datos_separados():
    cal_probs, cal_y = _calibration_data()
    apply_probs = np.array([[0.6, 0.3, 0.1], [0.2, 0.5, 0.3]])

    result = calibrate_vectorscaling(cal_probs, cal_y, apply_probs)

    assert result.shape == apply_probs.shape
    assert np.all(result >= 0)
    np.testing.assert_allclose(result.sum(axis=1), 1.0)


def test_evaluate_calibration_compara_metricas_raw_y_calibradas():
    y_true = np.array([0, 1, 2])
    raw = np.array([[0.7, 0.2, 0.1], [0.2, 0.6, 0.2], [0.1, 0.2, 0.7]])
    calibrated = np.array([[0.6, 0.3, 0.1], [0.25, 0.5, 0.25], [0.1, 0.3, 0.6]])

    result = evaluate_calibration(y_true, raw, calibrated)

    assert set(result) == {"raw", "calibrated"}
    assert result["raw"]["log_loss"] == pytest.approx(log_loss(y_true, raw))
    assert result["raw"]["brier"] == pytest.approx(brier_multiclass(y_true, raw))
    assert result["calibrated"]["ece"] == pytest.approx(
        ece_by_confidence(y_true, calibrated)
    )
