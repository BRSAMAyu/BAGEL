from bagel_target import scatter_plot


def test_1d_arrays():
    result = scatter_plot([1, 2, 3], [4, 5, 6])
    assert len(result["points"]) == 3
    assert result["points"][0] == {"x": 1.0, "y": 4.0}


def test_2d_arrays():
    result = scatter_plot([[1, 2], [3, 4]], [[5, 6], [7, 8]])
    assert len(result["points"]) == 4


def test_mixed_dimensions():
    result = scatter_plot([[1, 2, 3]], [10, 20, 30])
    assert len(result["points"]) == 3
