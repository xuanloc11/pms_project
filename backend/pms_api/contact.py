"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView

from . import contact_application as application


class ContactView(CommonMethodView):
    @staticmethod
    def dispatch_request():
        return application.handle_contact()


def __getattr__(name):
    return getattr(application, name)
