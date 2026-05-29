import numpy as np
from bagel_target import target

def test_valid_2d():
    X = np.array([[1, 2], [3, 4]])
    result = target(X)
    assert result.shape == (2, 2)

def test_1d_rejected():
    X = np.array([1, 2, 3])
    try:
        target(X)
        assert False, "Should have raised ValueError"
    except ValueError as e:
        assert "2D" in str(e)

def test_empty_2d():
    """Empty but 2D array should be accepted."""
    X = np.array([]).reshape(0, 2)
    result = target(X, ensure_2d=True)
    assert result.shape == (0, 2)

def test_none_rejected():
    try:
        target(None)
        assert False, "Should have raised ValueError"
    except ValueError as e:
        assert "None" in str(e)

def test_ensure_2d_false():
    X = np.array([1, 2, 3])
    result = target(X, ensure_2d=False)
    assert result.shape == (3,)
