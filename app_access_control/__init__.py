from . import controllers, models


def uninstall_hook(env):
    """Remove ir.config_parameter keys that were written at runtime by this module."""
    keys = ('app_access_control.mode', 'app_access_control.excluded_user_ids')
    env['ir.config_parameter'].sudo().search([('key', 'in', keys)]).unlink()


def post_init_hook(env):
    """Populate menu.item proxy for all existing ir.ui.menu records on install."""
    menu_item_obj = env['menu.item']
    existing = set(menu_item_obj.search([]).mapped('menu_id').ids)
    to_create = []
    for menu in env['ir.ui.menu'].search([]):
        if menu.id not in existing:
            to_create.append({'name': menu.display_name, 'menu_id': menu.id})
    if to_create:
        menu_item_obj.create(to_create)
