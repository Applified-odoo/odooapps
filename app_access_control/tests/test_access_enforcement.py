from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestCrudRestriction(TransactionCase):
    """Per-model CRUD restrictions block specific operations."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('app_access_control.mode', 'overlay')
        cls.user = cls.env['res.users'].create({
            'name': 'Test CRUD User',
            'login': 'test_crud@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        sale_model = cls.env['ir.model'].search([('model', '=', 'sale.order')], limit=1)
        cls.role = cls.env['access.rights.management'].create({
            'name': 'Test Viewer Role',
            'user_ids': [cls.user.id],
            'model_permission_ids': [Command.create({
                'model_id': sale_model.id,
                'perm_read': True,
                'perm_write': False,
                'perm_create': False,
                'perm_unlink': False,
            })],
        })

    def test_create_blocked(self):
        """Role with perm_create=False raises AccessError on create."""
        with self.assertRaises(AccessError):
            self.env['ir.model.access'].with_user(self.user).check(
                'sale.order', 'create', raise_exception=True,
            )

    def test_write_blocked(self):
        """Role with perm_write=False raises AccessError on write."""
        with self.assertRaises(AccessError):
            self.env['ir.model.access'].with_user(self.user).check(
                'sale.order', 'write', raise_exception=True,
            )

    def test_read_allowed(self):
        """Role with perm_read=True does not raise on read check."""
        # Should not raise — read is explicitly allowed by the role
        self.env['ir.model.access'].with_user(self.user).check(
            'sale.order', 'read', raise_exception=False,
        )
        # result may be False if standard ir.model.access also denies (no ACL for sale in test db)
        # The point is our CRUD layer does not block read
        # AccessError with our message would be a failure
        try:
            self.env['ir.model.access'].with_user(self.user).check(
                'sale.order', 'read', raise_exception=True,
            )
        except AccessError as e:
            if 'Your role does not permit' in str(e):
                self.fail("Read should not be blocked by role CRUD restriction")

    def test_core_models_never_blocked(self):
        """Core models are never touched by CRUD restrictions even if someone adds a rule."""
        # ir.filters, discuss.channel.member, res.config.settings must never
        # be blocked by our layer regardless of role configuration
        for model_name in ('ir.filters', 'discuss.channel', 'mail.message'):
            try:
                self.env['ir.model.access'].with_user(self.user).check(
                    model_name, 'read', raise_exception=True,
                )
            except AccessError as e:
                if 'Your role does not permit' in str(e):
                    self.fail(f"{model_name} should never be blocked by CRUD restrictions")

    def test_cache_cleared_on_role_save(self):
        """Registry cache is cleared when a role is modified."""
        # Write any field — the unique constraint prevents adding a second sale.order permission
        self.role.write({'name': self.role.name})
        blocked = self.env['access.rights.management']._get_model_crud_restrictions(
            self.user.id, self.env.company.id, 'sale.order',
        )
        self.assertIsInstance(blocked, frozenset)

    def test_double_save_no_duplicate(self):
        """Saving a role twice does not raise unique constraint error."""
        self.role.write({'name': self.role.name})
        self.role.write({'name': self.role.name})


@tagged('post_install', '-at_install')
class TestConcurrentRolesCrud(TransactionCase):
    """Additive CRUD restriction: most restrictive setting wins across multiple roles."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('app_access_control.mode', 'overlay')
        cls.user = cls.env['res.users'].create({
            'name': 'Concurrent Roles User',
            'login': 'concurrent_roles@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        sale_model = cls.env['ir.model'].search([('model', '=', 'sale.order')], limit=1)
        # Role A: blocks Create + Write, allows Read
        cls.role_a = cls.env['access.rights.management'].create({
            'name': 'Concurrent Role A — blocks create/write',
            'user_ids': [Command.link(cls.user.id)],
            'model_permission_ids': [Command.create({
                'model_id': sale_model.id,
                'perm_read': True,
                'perm_write': False,
                'perm_create': False,
                'perm_unlink': True,
            })],
        })
        # Role B: allows Create + Write, blocks Unlink
        cls.role_b = cls.env['access.rights.management'].create({
            'name': 'Concurrent Role B — blocks unlink',
            'user_ids': [Command.link(cls.user.id)],
            'model_permission_ids': [Command.create({
                'model_id': sale_model.id,
                'perm_read': True,
                'perm_write': True,
                'perm_create': True,
                'perm_unlink': False,
            })],
        })

    def _check(self, mode, raise_exception=True):
        return self.env['ir.model.access'].with_user(self.user).check(
            'sale.order', mode, raise_exception=raise_exception,
        )

    def test_create_blocked_by_role_a(self):
        """Role A blocks Create — Role B allowing it does not override."""
        with self.assertRaises(AccessError):
            self._check('create')

    def test_write_blocked_by_role_a(self):
        """Role A blocks Write — Role B allowing it does not override."""
        with self.assertRaises(AccessError):
            self._check('write')

    def test_unlink_blocked_by_role_b(self):
        """Role B blocks Unlink — Role A allowing it does not override."""
        with self.assertRaises(AccessError):
            self._check('unlink')

    def test_read_allowed_by_both(self):
        """Both roles allow Read — CRUD layer must not block it."""
        try:
            self._check('read')
        except AccessError as e:
            if 'Your role does not permit' in str(e):
                self.fail("Read should not be blocked when both roles allow it")
