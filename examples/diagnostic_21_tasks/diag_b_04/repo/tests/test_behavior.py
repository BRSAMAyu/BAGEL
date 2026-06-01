from bagel_target import stratified_split


def test_balanced_split():
    labels = ["A", "B", "A", "B", "A", "B"]
    folds = stratified_split(labels, 2)
    assert len(folds) == 2


def test_small_dataset():
    labels = ["A", "B", "A"]
    folds = stratified_split(labels, 5)
    assert len(folds) <= 2  # min count is 1, cap at 1


def test_single_class():
    labels = ["A"] * 10
    folds = stratified_split(labels, 3)
    assert len(folds) == 3
    total = sum(len(f) for f in folds)
    assert total == 10
