from odoo import api, fields, models


class MenuItem(models.Model):
    _name = "menu.item"
    _description = "Menu Item (proxy for ir.ui.menu)"
    _rec_name = "name"
    _order = "name asc"
    _menu_id_unique = models.Constraint(
        'unique(menu_id)',
        'Each ir.ui.menu can only have one proxy entry.',
    )

    name = fields.Char("Menu Path", required=True)
    menu_id = fields.Many2one("ir.ui.menu", "ir.ui.menu Record", ondelete="cascade")

    effective_group_ids = fields.Many2many(
        'res.groups',
        'menu_item_effective_group_rel',
        'menu_item_id',
        'group_id',
        string='Effective Groups',
        compute='_compute_effective_group_ids',
        store=True,
        help="Intersection of group_ids across the full ancestor chain. "
             "A user must be in at least one of these groups to reach this menu.",
    )

    @api.depends('menu_id')
    def _compute_effective_group_ids(self):
        Groups = self.env['res.groups']
        for item in self:
            effective = None  # None = no explicit restriction found yet
            menu = item.menu_id
            while menu:
                if menu.group_ids:
                    level = set(menu.group_ids.ids)
                    effective = level if effective is None else effective & level
                menu = menu.parent_id
            item.effective_group_ids = Groups.browse(list(effective)) if effective else Groups
