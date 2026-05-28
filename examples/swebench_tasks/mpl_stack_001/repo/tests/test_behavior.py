from bagel_target import Stack

def test_push_and_forward():
    s = Stack()
    s.push("a")
    s.push("b")
    s.back()
    assert s.current() == "a"
    result = s.forward()
    assert result == "b"

def test_forward_beyond_end():
    s = Stack()
    s.push("a")
    result = s.forward()
    assert result == "a", f"Forward at end should stay: got {result}"

def test_back_beyond_start():
    s = Stack()
    s.push("a")
    result = s.back()
    assert result == "a", f"Back at start should stay: got {result}"

def test_forward_on_empty():
    s = Stack()
    result = s.forward()
    assert result is None, f"Forward on empty should return None: got {result}"

def test_push_after_back():
    s = Stack()
    s.push("a")
    s.push("b")
    s.back()
    s.push("c")
    assert s.current() == "c"
    result = s.forward()
    assert result == "c", "Forward after push should return current"

def test_back_on_empty():
    s = Stack()
    result = s.back()
    assert result is None
