class Stack:
    def __init__(self):
        self._pos = -1
        self._elements = []

    def push(self, o):
        self._elements = self._elements[:self._pos + 1] + [o]
        self._pos = len(self._elements) - 1
        return o

    def forward(self):
        self._pos = min(self._pos + 1, len(self._elements) - 1)
        return self._elements[self._pos] if self._elements else None

    def back(self):
        self._pos = max(self._pos - 1, 0)
        return self._elements[self._pos] if self._elements else None

    def current(self):
        return self._elements[self._pos] if self._elements else None
