from bagel_target import target

def test_basic_response():
    body, status, headers = target({"message": "hello"})
    assert status == 200
    assert "application/json" in headers["Content-Type"]

def test_error_response():
    body, status, headers = target({"error": "not found"}, status=404)
    assert status == 404
    assert "application/json" in headers["Content-Type"]

def test_empty_body():
    body, status, headers = target({})
    assert body == "{}"
    assert "application/json" in headers["Content-Type"]

def test_list_response():
    body, status, headers = target([1, 2, 3])
    assert "application/json" in headers["Content-Type"]
