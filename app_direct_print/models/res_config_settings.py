from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    direct_print_default_mode = fields.Selection(
        related="company_id.direct_print_default_mode",
        string="Default Print Mode",
        readonly=False,
        help="Default behavior per company when clicking Print on PDF reports.",
    )

    direct_print_popup_report_ids = fields.Many2many(
        comodel_name="ir.actions.report",
        string="Reports Using Print Popup",
        domain="[('report_type', '=', 'qweb-pdf')]",
        compute="_compute_direct_print_report_ids",
        inverse="_inverse_direct_print_popup_report_ids",
        help="PDF reports that always open the browser printer dialog.",
    )
    direct_print_tab_report_ids = fields.Many2many(
        comodel_name="ir.actions.report",
        string="Reports Opening in New Tab",
        domain="[('report_type', '=', 'qweb-pdf')]",
        compute="_compute_direct_print_report_ids",
        inverse="_inverse_direct_print_tab_report_ids",
        help="PDF reports that always open in a new browser tab.",
    )
    direct_print_ask_report_ids = fields.Many2many(
        comodel_name="ir.actions.report",
        string="Reports Asking Every Time",
        domain="[('report_type', '=', 'qweb-pdf')]",
        compute="_compute_direct_print_report_ids",
        inverse="_inverse_direct_print_ask_report_ids",
        help="PDF reports that show the Print Options popup every time.",
    )

    @api.depends("company_id")
    def _compute_direct_print_report_ids(self):
        Report = self.env["ir.actions.report"].sudo()
        popup_reports = Report.search([("report_type", "=", "qweb-pdf"), ("direct_print_mode", "=", "popup")])
        tab_reports = Report.search([("report_type", "=", "qweb-pdf"), ("direct_print_mode", "=", "tab")])
        ask_reports = Report.search([("report_type", "=", "qweb-pdf"), ("direct_print_mode", "=", "ask")])
        for rec in self:
            rec.direct_print_popup_report_ids = popup_reports
            rec.direct_print_tab_report_ids = tab_reports
            rec.direct_print_ask_report_ids = ask_reports

    def _sync_report_mode(self, field_name, mode_value):
        Report = self.env["ir.actions.report"].sudo()
        for rec in self:
            selected_ids = set(rec[field_name].ids)
            previously_set = Report.search([
                ("report_type", "=", "qweb-pdf"),
                ("direct_print_mode", "=", mode_value),
            ])
            to_reset = previously_set.filtered(lambda r: r.id not in selected_ids)
            if to_reset:
                to_reset.write({"direct_print_mode": "default"})
            if selected_ids:
                Report.browse(list(selected_ids)).write({"direct_print_mode": mode_value})

    def _inverse_direct_print_popup_report_ids(self):
        self._sync_report_mode("direct_print_popup_report_ids", "popup")

    def _inverse_direct_print_tab_report_ids(self):
        self._sync_report_mode("direct_print_tab_report_ids", "tab")

    def _inverse_direct_print_ask_report_ids(self):
        self._sync_report_mode("direct_print_ask_report_ids", "ask")
