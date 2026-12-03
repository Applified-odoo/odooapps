from odoo import fields, models


class RoleAllowedIp(models.Model):
    _name = 'role.allowed.ip'
    _description = 'Allowed IP / Network'
    _order = 'ip_cidr asc'

    role_id = fields.Many2one('access.rights.management', required=True, ondelete='cascade', index=True)
    ip_cidr = fields.Char('IP / CIDR', required=True)
    description = fields.Char('Description')
