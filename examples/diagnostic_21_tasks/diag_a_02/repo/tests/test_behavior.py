import numpy as np
from scipy import sparse
from bagel_target import fit_linear


def test_dense_input():
    X = np.array([[1, 2], [3, 4], [5, 6]])
    y = np.array([3, 7, 11])
    coef = fit_linear(X, y)
    assert len(coef) == 2


def test_sparse_input():
    X = sparse.csr_matrix(np.array([[1, 0], [0, 1], [1, 1]]))
    y = np.array([1, 2, 3])
    coef = fit_linear(X, y)
    assert len(coef) == 2


def test_1d_input():
    X = np.array([1, 2, 3, 4])
    y = np.array([2, 4, 6, 8])
    coef = fit_linear(X, y)
    assert np.isclose(coef[0], 2.0)
