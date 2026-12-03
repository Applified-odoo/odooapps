from odoo import fields, models


class RoleWeekday(models.Model):
    _name = 'role.weekday'
    _description = 'Weekday'
    _order = 'weekday_number asc'

    name = fields.Char(required=True, export_string_translation=False)
    weekday_number = fields.Integer(required=True)  # 0=Mon, 6=Sun (Python weekday)

    _weekday_number_unique = models.Constraint(
        'unique(weekday_number)',
        'Each weekday can only appear once.',
    )
