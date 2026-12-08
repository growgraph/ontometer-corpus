import numpy
import pandas as pd

from ontometer_corpus.paper.structure import shape


def test_shape_reports_point_masses_and_skips_dip_on_small_samples():
    s = pd.Series([0] * 30 + [1, 2, 3])
    out = shape(s)
    assert out["n"] == 33 and abs(out["zero_share"] - 30 / 33) < 1e-9
    assert out["positive_median"] == 2 and numpy.isnan(out["dip_p"])


def test_shape_dip_does_not_reject_one_peak_with_ties():
    rng = numpy.random.default_rng(1)
    s = pd.Series(numpy.r_[numpy.zeros(200), rng.poisson(6, 800)])
    assert shape(s)["dip_p"] > 0.05


def test_shape_dip_rejects_two_separated_peaks():
    rng = numpy.random.default_rng(2)
    s = pd.Series(numpy.r_[rng.normal(10, 1, 500), rng.normal(30, 1, 500)])
    assert shape(s)["dip_p"] < 0.01


def test_shape_removes_every_point_mass_before_the_dip_test():
    rng = numpy.random.default_rng(3)
    hump = numpy.clip(rng.normal(0.5, 0.12, 500), 0.01, 0.99)
    s = pd.Series(numpy.r_[numpy.zeros(300), numpy.ones(200), hump])
    out = shape(s, bounded=True)
    assert out["dip_p"] > 0.05
    assert [v for v, _ in out["point_masses"]] == [0.0, 1.0]


def test_holm_adjusts_known_example():
    from ontometer_corpus.paper.structure import holm

    adjusted = holm([0.01, 0.04, 0.03, 0.005])
    assert numpy.allclose(adjusted, [0.03, 0.06, 0.06, 0.02])


def test_shape_keeps_integer_ties_and_removes_only_the_zero_bound():
    rng = numpy.random.default_rng(4)
    s = pd.Series(numpy.r_[numpy.zeros(250), rng.poisson(4, 1000) + 1])
    out = shape(s)
    assert out["dip_p"] > 0.05
    assert all(v == 0 for v, _ in out["point_masses"])


def test_shape_removes_a_small_zero_mass_for_a_bounded_metric():
    rng = numpy.random.default_rng(5)
    s = pd.Series(numpy.r_[numpy.zeros(10), rng.uniform(0.2, 0.8, 490)])
    out = shape(s, bounded=True)
    assert out["point_masses"] == [(0.0, 10 / 500)]
    assert out["positive_median"] > 0.2
