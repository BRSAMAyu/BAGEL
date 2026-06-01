def stratified_split(labels, n_splits):
    """Split labels into stratified folds assuming exact ratio preservation."""
    # BUG: Assumes stratified K-fold preserves exact ratios for small datasets
    n = len(labels)
    fold_size = n // n_splits
    folds = []
    for i in range(n_splits):
        start = i * fold_size
        end = start + fold_size if i < n_splits - 1 else n
        folds.append(labels[start:end])
    return folds
