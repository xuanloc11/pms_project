"""Synchronous transactional events; subscribers share the caller's transaction."""


class EventBus:
    def __init__(self):
        self._subscribers = []

    def subscribe(self, subscriber):
        if subscriber not in self._subscribers:
            self._subscribers.append(subscriber)

    def publish(self, event):
        for subscriber in tuple(self._subscribers):
            subscriber(event)
