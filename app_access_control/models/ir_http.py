import werkzeug.utils

from odoo import models
from odoo.http import request

from .access_rights_management import SessionRestrictionError


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _auth_method_user(cls):
        super()._auth_method_user()
        # Skip the check for the no-access page itself to prevent an infinite redirect loop
        if not request.httprequest.path.startswith('/app-access-control/'):
            request.env['access.rights.management']._check_session_restrictions()

    @classmethod
    def _handle_error(cls, exception):
        """Redirect to the no-access page instead of a raw 403 for IP/time restrictions."""
        if isinstance(exception, SessionRestrictionError) and request:
            reason = getattr(exception, 'restriction_reason', 'ip')
            return werkzeug.utils.redirect(
                f'/app-access-control/no-access?reason={reason}',
                code=302,
            )
        return super()._handle_error(exception)
