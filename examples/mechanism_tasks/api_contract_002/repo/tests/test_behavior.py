from bagel_target import target


def test_tuple_contract():
    assert target((0.75, "CAT")) == {"score": 0.75, "label": "cat"}


def test_dict_contract_from_new_api():
    assert target({"score": "0.5", "label": "DOG"}) == {"score": 0.5, "label": "dog"}
