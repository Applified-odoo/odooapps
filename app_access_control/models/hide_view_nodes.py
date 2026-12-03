import logging

from lxml import etree

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class HideViewNodes(models.Model):
    _name = "hide.view.nodes"
    _description = "Hide View Nodes (Buttons / Tabs)"

    @api.model_create_multi
    def create(self, vals_list):
        result = super().create(vals_list)
        self.env.registry.clear_cache()
        return result

    def write(self, vals):
        result = super().write(vals)
        self.env.registry.clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env.registry.clear_cache()
        return result

    access_rights_management_id = fields.Many2one(
        "access.rights.management",
        string="Access Role",
        ondelete="cascade",
        required=True,
        index=True,
    )

    model_id = fields.Many2one(
        "ir.model",
        string="Model",
        required=True,
        ondelete="cascade",
        index=True,
    )
    model_name = fields.Char(related="model_id.model", readonly=True, store=True, string="Technical Name")

    btn_store_model_nodes_ids = fields.Many2many(
        "store.model.nodes",
        "btn_hide_view_nodes_store_model_nodes_rel",
        "hide_id",
        "store_id",
        string="Hide Buttons",
        domain="[('node_option','=','button'), ('model_id','=',model_id)]",
    )
    page_store_model_nodes_ids = fields.Many2many(
        "store.model.nodes",
        "page_hide_view_nodes_store_model_nodes_rel",
        "hide_id",
        "store_id",
        string="Hide Tabs / Pages",
        domain="[('node_option','=','page'), ('model_id','=',model_id)]",
    )

    @api.onchange("model_id")
    def _onchange_model_id(self):
        """Auto-populate store.model.nodes with the model's buttons and tabs."""
        if not self.model_id or not self.model_name:
            return
        model_name = self.model_name
        if model_name not in self.env:
            return
        store_obj = self.env["store.model.nodes"]
        for view in self.env["ir.ui.view"].search([("model", "=", model_name), ("type", "=", "form")]):
            try:
                res = self.env[model_name].sudo().get_view(view_id=view.id, view_type="form")
                doc = etree.XML(res["arch"])
            except Exception as e:  # noqa: BLE001
                _logger.warning(
                    "[app_access_control] Failed to parse view %s for model %s: %s",
                    view.id, model_name, e,
                )
                continue
            self._populate_buttons(doc, store_obj)
            self._populate_pages(doc, store_obj)

    def _populate_buttons(self, doc, store_obj):
        for btn in doc.xpath("//button[@type='object' or @type='action']"):
            btn_name = btn.get("name")
            btn_str = btn.get("string") or ""
            if not btn_name or not btn_str:
                continue
            if not store_obj.search([
                ("model_id", "=", self.model_id.id),
                ("node_option", "=", "button"),
                ("attribute_name", "=", btn_name),
            ], limit=1):
                store_obj.create([{
                    "model_id": self.model_id.id,
                    "node_option": "button",
                    "attribute_name": btn_name,
                    "attribute_string": btn_str,
                    "button_type": btn.get("type"),
                }])

    def _populate_pages(self, doc, store_obj):
        for page in doc.xpath("//page[@string]"):
            page_str = page.get("string")
            page_name = page.get("name") or ""
            if not page_str:
                continue
            domain = [
                ("model_id", "=", self.model_id.id),
                ("node_option", "=", "page"),
                ("attribute_string", "=", page_str),
            ]
            if page_name:
                domain += [("attribute_name", "=", page_name)]
            if not store_obj.search(domain, limit=1):
                store_obj.create([{
                    "model_id": self.model_id.id,
                    "node_option": "page",
                    "attribute_name": page_name,
                    "attribute_string": page_str,
                }])


class StoreModelNodes(models.Model):
    _name = "store.model.nodes"
    _description = "Stored Model Buttons and Tabs"
    _rec_name = "attribute_string"
    _order = "model_id, node_option, attribute_string"

    model_id = fields.Many2one(
        "ir.model",
        string="Model",
        required=True,
        ondelete="cascade",
        index=True,
    )
    node_option = fields.Selection(
        [("button", "Button"), ("page", "Tab / Page")],
        string="Type",
        required=True,
    )
    attribute_name = fields.Char("name= attribute")
    attribute_string = fields.Char("Label (string=)", required=True)
    button_type = fields.Selection(
        [("object", "Object"), ("action", "Action")], string="Button Type",
    )

    @api.depends('attribute_string', 'attribute_name')
    def _compute_display_name(self):
        for rec in self:
            label = rec.attribute_string
            if rec.attribute_name:
                label = f"{label} ({rec.attribute_name})"
            rec.display_name = label
