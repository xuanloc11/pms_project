"""Loopback-only approximation of one Gunicorn gthread worker for M06."""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event
from werkzeug.serving import BaseWSGIServer


class FourThreadServer(BaseWSGIServer):
    multithread = True
    multiprocess = True

    def __init__(self, port, application):
        super().__init__("127.0.0.1", port, application)
        self.slots = threading.BoundedSemaphore(4)
        self.executor = ThreadPoolExecutor(max_workers=4)

    def get_request(self):
        # Leave overflow in the listen backlog, not an unbounded executor queue.
        self.slots.acquire()
        try:
            return super().get_request()
        except BaseException:
            self.slots.release()
            raise

    def process_request(self, request, client_address):
        self.executor.submit(self.handle_connection, request, client_address)

    def handle_connection(self, request, client_address):
        try:
            request.settimeout(30)
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            try:
                self.shutdown_request(request)
            finally:
                self.slots.release()

    def server_close(self):
        super().server_close()
        if hasattr(self, "executor"):
            self.executor.shutdown()


def instrument(app):
    """Return response-header timings. No SQL text, parameters or URLs are logged."""
    with app.app_context():
        engine = app.extensions["sqlalchemy"].engine
    local = threading.local()
    checkout = engine.pool.connect

    def timed_checkout():
        start = time.perf_counter()
        try:
            return checkout()
        finally:
            local.pool += time.perf_counter() - start

    engine.pool.connect = timed_checkout

    @event.listens_for(engine, "before_cursor_execute")
    def before(*args):
        local.query_start = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def after(*args):
        local.sql += time.perf_counter() - local.query_start
        local.queries += 1

    def application(environ, start_response):
        local.pool = local.sql = local.queries = 0
        start = time.perf_counter()
        cpu = time.thread_time()

        def timed_response(status, headers, exc_info=None):
            durations = (
                time.perf_counter() - start,
                local.pool,
                local.sql,
                time.thread_time() - cpu,
            )
            values = [str(os.getpid()), str(local.queries), *(f"{v * 1000:.3f}" for v in durations)]
            headers.append(("X-M06-Timing", ",".join(values)))
            return start_response(status, headers, exc_info)

        return app(environ, timed_response)

    return application
