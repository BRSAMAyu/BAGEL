from bagel_target import target

def test_dict_result():
    assert target({'status': 'ok'}) == True

def test_object_result():
    class R:
         status = 'ok'
    assert target(R()) == True

def test_tuple_result():
    assert target(('ok',)) == True
