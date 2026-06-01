import numpy as np

def fit_linear(X, y):
    """Fit linear regression assuming dense numpy array."""
    # BUG: Assumes X is always dense ndarray, never sparse
    X_arr = np.array(X)
    return np.linalg.lstsq(X_arr, y, rcond=None)[0]
