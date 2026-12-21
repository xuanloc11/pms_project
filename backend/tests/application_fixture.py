"""In-memory request context. SQL, audit and external ports are replaced per test."""

from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import patch

from common.errors import ApiError
from pms_api.ports import use_runtime


class ApplicationCase(TestCase):
    def setUp(self):
        self.data = {}
        self.port = Row(
            payload=lambda: self.data,
            request=Row(args={}, headers={}),
            state=Row(user=Row(id="actor"), tenant=Row(id="hotel", settings={"timezone": "UTC"})),
        )
        self.enterContext(use_runtime(self.port))

    def stub(self, module, name, **options):
        return self.enterContext(patch.object(module, name, **options))

    def assert_error(self, status, code, action, *args, **kwargs):
        with self.assertRaises(ApiError) as caught:
            action(*args, **kwargs)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))

    def sqlite(self, module, *models):
        """Keep the JSONB DDL adapter local to this engine. SQLite does not test RLS."""
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.connection.create_function("btrim", 1, lambda s: s.strip() if s else s)
        engine.dialect.type_compiler_instance.visit_JSONB = lambda *a, **kw: "JSON"
        for model in models:
            model.__table__.create(engine)
        session = self.enterContext(Session(engine))
        self.stub(module, "db", new=Row(session=session))
        return session
