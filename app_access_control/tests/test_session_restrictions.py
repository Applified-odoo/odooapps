"""Tests for time window, IP restriction, admin safeguards, and mode behaviour."""
from datetime import datetime as real_datetime
from unittest.mock import MagicMock, patch

import pytz

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

from odoo.addons.app_access_control import uninstall_hook
from odoo.addons.app_access_control.models.access_rights_management import (
    SessionRestrictionError,
)

_MODULE = 'odoo.addons.app_access_control.models.access_rights_management'


def _utc(year, month, day, hour, minute=0):
    """Helper: build a UTC-aware datetime."""
    return real_datetime(year, month, day, hour, minute, 0, tzinfo=pytz.UTC)


# 2024-01-01 is a Monday (weekday 0); +6 days = Sunday
_MON_10H = _utc(2024, 1, 1, 10)   # Monday  10:00 UTC
_MON_8H = _utc(2024, 1, 1, 8)   # Monday  08:00 UTC
_MON_19H = _utc(2024, 1, 1, 19)   # Monday  19:00 UTC
_MON_23H30 = _utc(2024, 1, 1, 23, 30)  # Monday 23:30 UTC
_SUN_10H = _utc(2024, 1, 7, 10)   # Sunday  10:00 UTC


@tagged('post_install', '-at_install')
class TestTimeWindowRestriction(TransactionCase):
    """Time-based access window blocks users outside their allowed hours/days."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_user = cls.env['res.users'].create({
            'name': 'Time Window Test User',
            'login': 'time_window_test@example.com',
            'tz': 'UTC',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        # Mon-Sat 09:00-18:00
        mon_sat = cls.env['role.weekday'].search([('weekday_number', 'in', [0, 1, 2, 3, 4, 5])])
        cls.role = cls.env['access.rights.management'].create({
            'name': 'Time Window Role',
            'user_ids': [Command.link(cls.test_user.id)],
            'time_restriction': True,
            'time_from': 9.0,
            'time_to': 18.0,
            'allowed_weekday_ids': [Command.set(mon_sat.ids)],
        })
        cls.arm = cls.env['access.rights.management']

    def _patch_now(self, fixed_dt):
        mock = MagicMock()
        mock.now.return_value = fixed_dt
        return patch(f'{_MODULE}.datetime', mock)

    def test_within_window_no_exception(self):
        """Monday 10:00 is inside 09:00-18:00 window → no exception."""
        with self._patch_now(_MON_10H):
            self.arm._check_time_window(self.role)  # must not raise

    def test_after_window_raises(self):
        """Monday 19:00 is past 18:00 → SessionRestrictionError reason=time."""
        with self._patch_now(_MON_19H):
            with self.assertRaises(SessionRestrictionError) as ctx:
                self.arm._check_time_window(self.role)
        self.assertEqual(ctx.exception.restriction_reason, 'time')

    def test_before_window_raises(self):
        """Monday 08:00 is before 09:00 → SessionRestrictionError reason=time."""
        with self._patch_now(_MON_8H):
            with self.assertRaises(SessionRestrictionError) as ctx:
                self.arm._check_time_window(self.role)
        self.assertEqual(ctx.exception.restriction_reason, 'time')

    def test_sunday_blocked(self):
        """Sunday is not in Mon-Sat → SessionRestrictionError reason=time."""
        with self._patch_now(_SUN_10H):
            with self.assertRaises(SessionRestrictionError) as ctx:
                self.arm._check_time_window(self.role)
        self.assertEqual(ctx.exception.restriction_reason, 'time')

    def test_no_restriction_no_exception(self):
        """Role with time_restriction=False is never blocked regardless of time."""
        role = self.env['access.rights.management'].create({
            'name': 'No Time Role',
            'user_ids': [Command.link(self.test_user.id)],
        })
        with self._patch_now(_MON_19H):
            self.arm._check_time_window(role)  # must not raise
        role.unlink()

    def test_overnight_window_inside(self):
        """Overnight window 22:00-06:00: Monday 23:30 is inside → no exception."""
        all_days = self.env['role.weekday'].search([])
        role = self.env['access.rights.management'].create({
            'name': 'Overnight Inside Role',
            'user_ids': [Command.link(self.test_user.id)],
            'time_restriction': True,
            'time_from': 22.0,
            'time_to': 6.0,
            'allowed_weekday_ids': [Command.set(all_days.ids)],
        })
        with self._patch_now(_MON_23H30):
            self.arm._check_time_window(role)  # must not raise
        role.unlink()

    def test_overnight_window_outside(self):
        """Overnight window 22:00-06:00: Monday 10:00 is outside → SessionRestrictionError."""
        all_days = self.env['role.weekday'].search([])
        role = self.env['access.rights.management'].create({
            'name': 'Overnight Outside Role',
            'user_ids': [Command.link(self.test_user.id)],
            'time_restriction': True,
            'time_from': 22.0,
            'time_to': 6.0,
            'allowed_weekday_ids': [Command.set(all_days.ids)],
        })
        with self._patch_now(_MON_10H):
            with self.assertRaises(SessionRestrictionError) as ctx:
                self.arm._check_time_window(role)
        self.assertEqual(ctx.exception.restriction_reason, 'time')
        role.unlink()


@tagged('post_install', '-at_install')
class TestIPRestriction(TransactionCase):
    """IP allowlist blocks users whose request IP is not in an allowed CIDR."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_user = cls.env['res.users'].create({
            'name': 'IP Test User',
            'login': 'ip_test@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        cls.role = cls.env['access.rights.management'].create({
            'name': 'IP Role 127',
            'user_ids': [Command.link(cls.test_user.id)],
            'ip_restriction': True,
            'allowed_ip_ids': [Command.create({'ip_cidr': '127.0.0.1'})],
        })
        cls.arm = cls.env['access.rights.management']

    def _patch_remote(self, ip):
        mock_req = MagicMock()
        mock_req.httprequest.environ = {'REMOTE_ADDR': ip}
        return patch(f'{_MODULE}.http'), mock_req

    def _check(self, roles, remote_ip):
        mock_req = MagicMock()
        mock_req.httprequest.environ = {'REMOTE_ADDR': remote_ip}
        with patch(f'{_MODULE}.http') as mock_http:
            mock_http.request = mock_req
            self.arm._check_ip_allowlist(roles)

    def _check_raises(self, roles, remote_ip):
        mock_req = MagicMock()
        mock_req.httprequest.environ = {'REMOTE_ADDR': remote_ip}
        with patch(f'{_MODULE}.http') as mock_http:
            mock_http.request = mock_req
            with self.assertRaises(SessionRestrictionError) as ctx:
                self.arm._check_ip_allowlist(roles)
        return ctx.exception

    def test_allowed_ip_no_exception(self):
        """Request from 127.0.0.1 matches the allowlist → no exception."""
        self._check(self.role, '127.0.0.1')

    def test_blocked_ip_raises(self):
        """Request from 10.0.0.1 is not in the allowlist → SessionRestrictionError."""
        exc = self._check_raises(self.role, '10.0.0.1')
        self.assertEqual(exc.restriction_reason, 'ip')

    def test_cidr_range_allowed(self):
        """192.168.1.50 is inside 192.168.1.0/24 → no exception."""
        role = self.env['access.rights.management'].create({
            'name': 'CIDR Allow Role',
            'user_ids': [Command.link(self.test_user.id)],
            'ip_restriction': True,
            'allowed_ip_ids': [Command.create({'ip_cidr': '192.168.1.0/24'})],
        })
        self._check(role, '192.168.1.50')
        role.unlink()

    def test_cidr_range_blocked(self):
        """192.168.2.1 is outside 192.168.1.0/24 → SessionRestrictionError."""
        role = self.env['access.rights.management'].create({
            'name': 'CIDR Block Role',
            'user_ids': [Command.link(self.test_user.id)],
            'ip_restriction': True,
            'allowed_ip_ids': [Command.create({'ip_cidr': '192.168.1.0/24'})],
        })
        exc = self._check_raises(role, '192.168.2.1')
        self.assertEqual(exc.restriction_reason, 'ip')
        role.unlink()

    def test_no_restriction_no_exception(self):
        """Role with ip_restriction=False never raises regardless of IP."""
        role = self.env['access.rights.management'].create({
            'name': 'No IP Role',
            'user_ids': [Command.link(self.test_user.id)],
        })
        self._check(role, '1.2.3.4')
        role.unlink()

    def test_multiple_ips_first_match_wins(self):
        """Role with two IPs: request from second IP is also allowed."""
        role = self.env['access.rights.management'].create({
            'name': 'Multi IP Role',
            'user_ids': [Command.link(self.test_user.id)],
            'ip_restriction': True,
            'allowed_ip_ids': [
                Command.create({'ip_cidr': '10.0.0.1'}),
                Command.create({'ip_cidr': '10.0.0.2'}),
            ],
        })
        self._check(role, '10.0.0.2')
        role.unlink()


@tagged('post_install', '-at_install')
class TestAdminSafeguards(TransactionCase):
    """Validation guards prevent admins from accidentally locking themselves or users out."""

    def test_strict_mode_without_excluded_user_raises(self):
        """set_values() with mode=strict and empty excluded users raises ValidationError."""
        settings = self.env['res.config.settings'].create({})
        settings.app_access_control_mode = 'strict'
        settings.app_access_control_excluded_user_ids = [Command.set([])]
        with self.assertRaises(ValidationError) as ctx:
            settings.set_values()
        self.assertIn('Excluded User', str(ctx.exception))

    def test_strict_mode_with_excluded_user_saves(self):
        """set_values() with mode=strict and at least one excluded user succeeds."""
        settings = self.env['res.config.settings'].create({})
        settings.app_access_control_mode = 'strict'
        settings.app_access_control_excluded_user_ids = [Command.link(self.env.uid)]
        settings.set_values()  # must not raise
        # restore overlay so other tests are not affected
        settings.app_access_control_mode = 'overlay'
        settings.set_values()

    def test_ip_restriction_create_without_ips_raises(self):
        """Creating a role with ip_restriction=True and no IPs raises ValidationError."""
        with self.assertRaises(ValidationError) as ctx:
            self.env['access.rights.management'].create({
                'name': 'IP No IPs Role',
                'ip_restriction': True,
            })
        self.assertIn('IP Restriction', str(ctx.exception))

    def test_ip_restriction_removing_all_ips_raises(self):
        """Writing a role to clear all IPs while ip_restriction=True raises ValidationError."""
        role = self.env['access.rights.management'].create({
            'name': 'IP Clear Role',
            'ip_restriction': True,
            'allowed_ip_ids': [Command.create({'ip_cidr': '127.0.0.1'})],
        })
        with self.assertRaises(ValidationError):
            role.write({'allowed_ip_ids': [Command.clear()]})
        role.unlink()

    def test_group_overlap_constraint(self):
        """A group in both add_groups_ids and remove_groups_ids raises ValidationError."""
        grp = self.env['res.groups'].create({'name': 'Safeguard Test Group'})
        with self.assertRaises(ValidationError):
            self.env['access.rights.management'].create({
                'name': 'Overlap Role',
                'add_groups_ids': [Command.link(grp.id)],
                'remove_groups_ids': [Command.link(grp.id)],
            })

    def test_uninstall_hook_removes_config_params(self):
        """uninstall_hook deletes both app_access_control ir.config_parameter keys."""
        param = self.env['ir.config_parameter'].sudo()
        param.set_param('app_access_control.mode', 'overlay')
        param.set_param('app_access_control.excluded_user_ids', '')
        uninstall_hook(self.env)
        remaining = param.search([('key', 'in', (
            'app_access_control.mode',
            'app_access_control.excluded_user_ids',
        ))])
        self.assertFalse(remaining)


@tagged('post_install', '-at_install')
class TestStrictModeMenuBehaviour(TransactionCase):
    """Strict mode: users with no role are denied everything; users with a role are not."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.unassigned = cls.env['res.users'].create({
            'name': 'Strict Unassigned',
            'login': 'strict_unassigned@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        cls.assigned = cls.env['res.users'].create({
            'name': 'Strict Assigned',
            'login': 'strict_assigned@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
        })
        # Need a real menu.item proxy for the visible_menu_ids whitelist test
        settings_menu = cls.env.ref('base.menu_administration', raise_if_not_found=False)
        menu_proxy = False
        if settings_menu:
            menu_proxy = cls.env['menu.item'].search(
                [('menu_id', '=', settings_menu.id)], limit=1,
            )
        cls.role = cls.env['access.rights.management'].create({
            'name': 'Strict Mode Role',
            'user_ids': [Command.link(cls.assigned.id)],
            # visible_menu_ids required: in strict mode a role with no whitelist still gives deny_all=True
            'visible_menu_ids': [Command.link(menu_proxy.id)] if menu_proxy else [],
        })
        cls.has_menu_proxy = bool(menu_proxy)
        cls.arm = cls.env['access.rights.management']
        cls.company_id = cls.env.company.id

    def test_unassigned_user_strict_mode_deny_all(self):
        """Unassigned user in strict mode → deny_all=True."""
        _, _, deny_all = self.arm._get_menu_rules_for_user(
            self.unassigned.id, self.company_id, mode='strict',
        )
        self.assertTrue(deny_all)

    def test_assigned_user_strict_mode_no_deny(self):
        """Assigned user with whitelisted menus in strict mode → deny_all=False."""
        if not self.has_menu_proxy:
            self.skipTest("No menu.item proxy — run post_init_hook first")
        _, _, deny_all = self.arm._get_menu_rules_for_user(
            self.assigned.id, self.company_id, mode='strict',
        )
        self.assertFalse(deny_all)

    def test_unassigned_user_overlay_mode_no_deny(self):
        """Unassigned user in overlay mode → deny_all=False (Odoo standard permissions apply)."""
        _, _, deny_all = self.arm._get_menu_rules_for_user(
            self.unassigned.id, self.company_id, mode='overlay',
        )
        self.assertFalse(deny_all)
