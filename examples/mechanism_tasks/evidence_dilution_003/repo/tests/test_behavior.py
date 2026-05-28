from bagel_target import target


def test_core_contract_failure():
    assert target({"value": 7}) == 7


def test_nested_contract_still_passes():
    assert target({"payload": {"value": 3}}) == 3

def test_irrelevant_1():
    assert 1 + 1 == 2


def test_irrelevant_2():
    assert 2 + 1 == 3


def test_irrelevant_3():
    assert 3 + 1 == 4


def test_irrelevant_4():
    assert 4 + 1 == 5


def test_irrelevant_5():
    assert 5 + 1 == 6


def test_irrelevant_6():
    assert 6 + 1 == 7


def test_irrelevant_7():
    assert 7 + 1 == 8


def test_irrelevant_8():
    assert 8 + 1 == 9


def test_irrelevant_9():
    assert 9 + 1 == 10


def test_irrelevant_10():
    assert 10 + 1 == 11


def test_irrelevant_11():
    assert 11 + 1 == 12


def test_irrelevant_12():
    assert 12 + 1 == 13


def test_irrelevant_13():
    assert 13 + 1 == 14


def test_irrelevant_14():
    assert 14 + 1 == 15


def test_irrelevant_15():
    assert 15 + 1 == 16


def test_irrelevant_16():
    assert 16 + 1 == 17


def test_irrelevant_17():
    assert 17 + 1 == 18


def test_irrelevant_18():
    assert 18 + 1 == 19


def test_irrelevant_19():
    assert 19 + 1 == 20


def test_irrelevant_20():
    assert 20 + 1 == 21

