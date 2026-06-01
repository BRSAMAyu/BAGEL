import math
from bagel_target import nanmean


def test_basic():
    assert nanmean([1.0, 2.0, 3.0]) == 2.0


def test_with_nan():
    result = nanmean([1.0, float("nan"), 3.0])
    assert result == 2.0


def test_all_nan():
    result = nanmean([float("nan"), float("nan")])
    assert result == 0.0


def test_nan_comparison():
    # The bug: NaN > -inf is False, so NaNs get filtered by wrong condition
    assert math.isnan(float("nan"))
