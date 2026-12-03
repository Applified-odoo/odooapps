import werkzeug.utils

from odoo import http
from odoo.http import request

from odoo.addons.app_access_control.models.access_rights_management import (
    SessionRestrictionError,
)


class NoAccessController(http.Controller):

    @http.route('/app-access-control/session-info', type='jsonrpc', auth='user', website=False)
    def session_info(self):
        """Return mode and whether the current user has an active role.
        Used by the JS noAccessService to decide if zero apps means 'blocked by this module'.
        """
        env = request.env
        mode = env['ir.config_parameter'].sudo().get_param('app_access_control.mode', 'overlay')
        uid = env.uid
        company_id = env.company.id
        has_role = bool(env['access.rights.management'].sudo().search([
            ('user_ids', 'in', uid),
            ('active', '=', True),
        ]).filtered(lambda r: not r.company_ids or company_id in r.company_ids.ids))
        return {'mode': mode, 'has_role': has_role}

    @http.route('/app-access-control/no-access', type='http', auth='user', website=False)
    def no_access(self, reason='', **kwargs):
        # Re-check on every load: if the restriction has been lifted (admin
        # re-added the IP or changed the time window), redirect back to Odoo
        # so a simple hard-reload lets the user back in without signing out.
        try:
            request.env['access.rights.management']._check_session_restrictions()
            return werkzeug.utils.redirect('/odoo', code=302)
        except SessionRestrictionError:
            pass
        return request.render('app_access_control.no_access_page', {
            'user_name': request.env.user.name,
            'reason': reason,
        })
