from bagel_target import send_file


def test_send_file():
    result = send_file("/tmp/test.txt")
    assert result == {"file": "/tmp/test.txt"}
