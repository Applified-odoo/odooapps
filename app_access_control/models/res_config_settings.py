from odoo import _, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    app_access_control_mode = fields.Selection(
        [
            ('overlay', 'Overlay — keep existing Odoo permissions, add restrictions on top'),
            ('strict', 'Strict — role owns everything; unassigned users see nothing'),
        ],
        string='Permission Mode',
        config_parameter='app_access_control.mode',
        default='overlay',
    )

    app_access_control_excluded_user_ids = fields.Many2many(
        'res.users',
        string='Excluded Users',
        help='These users always see all menus, bypassing Strict mode. Add yourself before enabling Strict.',
    )

    def get_values(self):
        res = super().get_values()
        param = self.env['ir.config_parameter'].sudo().get_param(
            'app_access_control.excluded_user_ids', '',
        )
        user_ids = [int(x) for x in param.split(',') if x.strip().isdigit()]
        res['app_access_control_excluded_user_ids'] = [Command.set(user_ids)]
        return res

    def set_values(self):
        if self.app_access_control_mode == 'strict' and not self.app_access_control_excluded_user_ids:
            raise ValidationError(_(
                "Add at least one Excluded User before enabling Strict mode — "
                "otherwise you will be locked out of all menus.",
            ))
        super().set_values()
        self.env['ir.config_parameter'].sudo().set_param(
            'app_access_control.excluded_user_ids',
            ','.join(str(uid) for uid in self.app_access_control_excluded_user_ids.ids),
        )
        self.env.registry.clear_cache()
