from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDirectPrint(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Report = cls.env["ir.actions.report"]
        cls.test_report = cls.Report.search([("report_type", "=", "qweb-pdf")], limit=1)
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.demo_user = cls.env["res.users"].create({
            "name": "Direct Print Test User",
            "login": "dp_test_user@example.com",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
        })

    def test_01_default_mode_is_download(self):
        self.test_report.direct_print_mode = "default"
        self.env.company.direct_print_default_mode = "download"
        mode = self.Report.with_user(self.demo_user).get_direct_print_mode(
            self.test_report.report_name
        )
        self.assertEqual(mode, "download")

    def test_02_priority_report_over_user_over_company(self):
        self.env.company.direct_print_default_mode = "tab"
        self.demo_user.direct_print_mode = "default"
        self.test_report.direct_print_mode = "default"
        self.assertEqual(
            self.Report.with_user(self.demo_user).get_direct_print_mode(self.test_report.report_name),
            "tab",
        )

        self.demo_user.direct_print_mode = "ask"
        self.assertEqual(
            self.Report.with_user(self.demo_user).get_direct_print_mode(self.test_report.report_name),
            "ask",
        )

        self.test_report.direct_print_mode = "popup"
        self.assertEqual(
            self.Report.with_user(self.demo_user).get_direct_print_mode(self.test_report.report_name),
            "popup",
        )

    def test_03_admin_implies_direct_print_manager(self):
        self.assertTrue(
            self.admin_user.has_group("app_direct_print.group_direct_print_manager")
        )
        self.assertFalse(
            self.demo_user.has_group("app_direct_print.group_direct_print_manager")
        )
