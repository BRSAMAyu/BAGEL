from io import BytesIO
from bagel_target import handle_request


def test_bytes_body():
    req = {"body": b"hello world"}
    result = handle_request(req)
    assert result["status"] == 200
    assert result["content_length"] == 11


def test_stream_body():
    req = {"body": BytesIO(b"streaming content")}
    result = handle_request(req)
    assert result["status"] == 200
    assert result["content_length"] == 17


def test_large_stream():
    data = b"x" * 100000
    req = {"body": BytesIO(data)}
    result = handle_request(req)
    assert result["content_length"] == 100000
