from odoo import _, api, models
from odoo.exceptions import AccessError

# Models exempt from per-model CRUD restrictions.
_NEVER_BLOCK = frozenset({
    'ir.model', 'ir.model.fields', 'ir.model.access', 'ir.rule',
    'ir.ui.menu', 'ir.ui.view', 'ir.actions.act_window', 'ir.actions.client',
    'ir.actions.report', 'ir.actions.server', 'ir.config_parameter',
    'ir.attachment', 'ir.sequence',
    'res.users', 'res.groups', 'res.company', 'res.partner',
    'res.currency', 'res.lang', 'res.country', 'res.country.state',
    'mail.message', 'discuss.channel', 'mail.activity', 'mail.notification',
    'mail.followers', 'mail.tracking.value',
    'bus.bus', 'web_tour.tour', 'web_tour.tour.step',
    # This module's own models
    'access.rights.management', 'menu.item',
    'role.weekday', 'role.allowed.ip', 'role.model.permission',
})


class IrModelAccess(models.Model):
    _inherit = 'ir.model.access'

    @api.model
    def check(self, model, mode='read', raise_exception=True):
        if self.env.su:
            return True

        # Per-model CRUD restrictions layered on top of standard Odoo ACL.
        # deny_all / strict-mode block is enforced at the menu layer
        # in ir_ui_menu._filter_visible_menus() — not here, so core Odoo models
        # such as ir.filters, discuss.channel.member, res.config.settings are
        # never accidentally blocked by role configuration.
        if model not in _NEVER_BLOCK:
            blocked = self.env['access.rights.management']._get_model_crud_restrictions(
                self.env.uid, self.env.company.id, model,
            )
            if mode in blocked:
                if raise_exception:
                    raise AccessError(_(
                        "Access Denied: Your role does not permit '%(mode)s' on this document type.",
                        mode=mode,
                    ))
                return False

        return super().check(model, mode, raise_exception)
