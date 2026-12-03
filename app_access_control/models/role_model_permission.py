from odoo import fields, models


class RoleModelPermission(models.Model):
    _name = 'role.model.permission'
    _description = 'Role Model Permission'
    _order = 'model_id asc'

    role_id = fields.Many2one('access.rights.management', required=True, ondelete='cascade', index=True)
    model_id = fields.Many2one('ir.model', 'Model', required=True, ondelete='cascade')
    perm_read = fields.Boolean('Read', default=True)
    perm_write = fields.Boolean('Write', default=True)
    perm_create = fields.Boolean('Create', default=True)
    perm_unlink = fields.Boolean('Delete', default=True)

    _role_model_unique = models.Constraint(
        'unique(role_id, model_id)',
        'Each model can only have one permission rule per role.',
    )
