from bagel_target import CookieJar

def test_set_and_get():
    jar = CookieJar()
    jar.set("session", "abc")
    assert jar.get("session") == "abc"

def test_setdefault_new_key():
    jar = CookieJar()
    result = jar.setdefault("theme", "dark")
    assert result == "dark"
    assert jar.get("theme") == "dark"

def test_setdefault_existing_key():
    jar = CookieJar()
    jar.set("theme", "light")
    result = jar.setdefault("theme", "dark")
    assert result == "light", f"Expected 'light' but got '{result}'"
    assert jar.get("theme") == "light"
