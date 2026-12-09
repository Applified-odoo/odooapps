from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    direct_print_mode = fields.Selection(
        selection=[
            ("default", "Use Company Default"),
            ("popup", "Open Print Popup"),
            ("tab", "Open PDF in New Tab"),
            ("ask", "Ask Every Time"),
            ("download", "Download PDF"),
        ],
        string="Direct Print Mode",
        default="default",
        groups="app_direct_print.group_direct_print_manager",
        help="User-level override for PDF printing behavior (editable only by Direct Print Managers / Admins).",
    )
