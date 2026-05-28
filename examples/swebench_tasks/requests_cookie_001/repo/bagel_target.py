class CookieJar:
    def __init__(self):
        self._cookies = {}

    def set(self, name, value):
        self._cookies[name] = value

    def get(self, name, default=None):
        return self._cookies.get(name, default)

    def setdefault(self, name, default=None):
        if name not in self._cookies:
            self._cookies[name] = default
        return default
