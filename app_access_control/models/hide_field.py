import ast
import logging

from lxml import etree

from odoo import SUPERUSER_ID, api, fields, models

_logger = logging.getLogger(__name__)


class HideField(models.Model):
    _name = "hide.field"
    _description = "Hide Field Rule"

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

    field_id = fields.Many2many(
        "ir.model.fields",
        "hide_field_fields_rel",
        "hide_field_id",
        "field_id",
        string="Fields",
        domain="[('model_id', '=', model_id), ('ttype', 'not in', ['one2many', 'many2many'])]",
    )

    invisible = fields.Boolean("Invisible")
    readonly = fields.Boolean("Read-Only")
    required = fields.Boolean("Required")
    external_link = fields.Boolean(
        "Lock Many2One",
        help="Disables open/create/edit on many2one fields (no_open, no_create, no_edit options).",
    )


class BaseModel(models.AbstractModel):
    """Override get_views on every model to inject field/button/tab hiding rules at runtime."""
    _inherit = "base"

    @api.model
    def get_views(self, views, options=None):
        res = super().get_views(views, options)

        if not res.get("views"):
            return res

        model_name = self._name

        # Never apply to access-control meta-models (avoids recursion / breakage)
        skip_models = {
            'access.rights.management', 'hide.field', 'hide.view.nodes',
            'store.model.nodes', 'menu.item',
        }
        if model_name in skip_models:
            return res

        if self.env.uid == SUPERUSER_ID or self.env.user._is_public():
            return res
        if self.env.uid in self.env['access.rights.management']._get_excluded_user_ids():
            return res

        field_rules, btn_names, page_rules = self.env['access.rights.management']._get_view_rules_for_user(
            self.env.uid, self.env.company.id, model_name,
        )
        if not field_rules and not btn_names and not page_rules:
            return res

        for view_type, view_data in res.get("views", {}).items():
            if not view_data.get("arch"):
                continue
            try:
                arch = etree.fromstring(view_data["arch"])
                modified = False

                for field_names, invisible, readonly, required, external_link in field_rules:
                    for field_name in field_names:
                        for node in arch.xpath("//field[@name=$val]", val=field_name):
                            if external_link:
                                opts = {}
                                if "options" in node.attrib:
                                    try:
                                        opts = ast.literal_eval(node.attrib["options"])
                                    except Exception:  # noqa: BLE001
                                        pass
                                opts.update({"no_edit": True, "no_create": True, "no_open": True})
                                node.attrib["options"] = str(opts)
                            if invisible:
                                node.set("invisible", "1")
                            if readonly:
                                node.set("readonly", "1")
                            if required:
                                node.set("required", "1")
                            modified = True

                for btn_name in btn_names:
                    for node in arch.xpath("//button[@name=$val]", val=btn_name):
                        node.set("invisible", "1")
                        modified = True

                for attr, value in page_rules:
                    for node in arch.xpath(f"//page[@{attr}=$val]", val=value):
                        node.set("invisible", "1")
                        modified = True

                if modified:
                    view_data["arch"] = etree.tostring(arch, encoding="unicode")

            except etree.XMLSyntaxError as e:
                _logger.error(
                    "[app_access_control] Invalid arch for model '%s' view '%s': %s",
                    model_name, view_type, e,
                )

        return res
