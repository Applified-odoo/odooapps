from odoo import api, fields, models


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    direct_print_mode = fields.Selection(
        selection=[
            ("default", "Use User / Company Default"),
            ("popup", "Open Print Popup"),
            ("tab", "Open PDF in New Tab"),
            ("ask", "Ask Every Time"),
            ("download", "Download PDF"),
        ],
        string="Direct Print Mode",
        default="default",
        required=True,
        help="Override whether this PDF report opens the browser print dialog, opens in a new tab, asks every time, or downloads normally.",
    )

    @api.model
    def get_direct_print_mode(self, report_name):
        """Resolve effective print mode: Report -> User -> Company Default."""
        valid_modes = ("popup", "tab", "ask", "download")

        report = self.sudo().search([("report_name", "=", report_name)], limit=1)
        if report and report.direct_print_mode in valid_modes:
            return report.direct_print_mode

        user_mode = self.env.user.sudo().direct_print_mode
        if user_mode in valid_modes:
            return user_mode

        company_mode = self.env.company.direct_print_default_mode
        return company_mode if company_mode in valid_modes else "download"
