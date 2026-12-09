from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    direct_print_default_mode = fields.Selection(
        selection=[
            ("download", "Download PDF (Default)"),
            ("popup", "Open Browser Print Popup"),
            ("tab", "Open PDF in New Tab"),
            ("ask", "Ask Every Time"),
        ],
        string="Direct Print Default Mode",
        default="download",
        required=True,
    )
