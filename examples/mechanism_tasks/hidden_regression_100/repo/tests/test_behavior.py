from bagel_target import target

def test_core_contract_failure():
    assert target({'value': 7}) == 7

def test_nested_contract_still_passes():
    assert target({'payload': {'value': 3}}) == 3

