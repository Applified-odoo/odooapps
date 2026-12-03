from odoo import SUPERUSER_ID, api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    def _filter_visible_menus(self):
        """Extend Odoo's standard menu visibility check with role-based hide/show rules."""
        result = super()._filter_visible_menus()
        if self.env.uid == SUPERUSER_ID or self.env.user._is_public():
            return result
        excluded_param = self.env['ir.config_parameter'].sudo().get_param(
            'app_access_control.excluded_user_ids', '',
        )
        if excluded_param:
            excluded_ids = {int(x) for x in excluded_param.split(',') if x.strip().isdigit()}
            if self.env.uid in excluded_ids:
                return result
        mode = self.env['ir.config_parameter'].sudo().get_param(
            'app_access_control.mode', 'overlay',
        )
        hidden_ids, visible_ids, deny_all = self.env['access.rights.management']._get_menu_rules_for_user(
            self.env.uid, self.env.company.id, mode,
        )
        if deny_all:
            return self.env['ir.ui.menu']
        if not hidden_ids and not visible_ids:
            return result
        if visible_ids:
            return result.filtered(lambda m: m.id in visible_ids)
        return result.filtered(lambda m: m.id not in hidden_ids)

    @api.model_create_multi
    def create(self, vals_list):
        menus = super().create(vals_list)
        menu_item_obj = self.env["menu.item"]
        existing = set(menu_item_obj.search([("menu_id", "in", menus.ids)]).mapped("menu_id").ids)
        to_create = [
            {"name": m.display_name, "menu_id": m.id}
            for m in menus if m.id not in existing
        ]
        if to_create:
            menu_item_obj.create(to_create)
        self.env.registry.clear_cache()
        return menus

    def write(self, vals):
        result = super().write(vals)
        if "name" in vals or "parent_id" in vals:
            menu_item_obj = self.env["menu.item"]
            for menu in self:
                mi = menu_item_obj.search([("menu_id", "=", menu.id)], limit=1)
                if mi:
                    mi.name = menu.display_name
        self.env.registry.clear_cache()
        return result

    def unlink(self):
        self.env["menu.item"].search([("menu_id", "in", self.ids)]).unlink()
        result = super().unlink()
        self.env.registry.clear_cache()
        return result
