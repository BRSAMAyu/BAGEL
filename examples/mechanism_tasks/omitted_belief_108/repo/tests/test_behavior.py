from bagel_target import target

def test_full_config():
    assert target({'host': 'localhost', 'port': 8080}) == 'localhost:8080'

def test_partial_config():
    assert target({'host': 'localhost'}) == 'localhost:80'
    assert target({'port': 9090}) == 'localhost:9090'
