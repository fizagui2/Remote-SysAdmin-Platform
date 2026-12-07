import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from .decorators import agent_token
from .enrollment import (
    CODE_ALPHABET,
    CODE_LENGTH,
    create_enrollment_code,
    format_code,
    hash_token,
    normalize_code,
)
from .models import Command, Computer, EnrollmentCode
from .views import _save_snapshot


class LoggedInClientMixin:
    """Logs the test client in, since the dashboard's status endpoints require it.

    The agent endpoints themselves don't check the session, so the agent POSTs
    in these tests behave the same as they would from the real agent. Machines
    the agent creates have no owner, so a test calls claim_machines() before
    reading them back; OwnershipTests covers who can see what.
    """

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user(
            username="tester@example.com", email="tester@example.com", password="test-pass-123",
        )
        self.client.force_login(self.user)

    def claim_machines(self):
        """Give the test user every unowned machine, as enrolling them would."""
        Computer.objects.filter(owner__isnull=True).update(owner=self.user)


class AgentEndpointTests(LoggedInClientMixin, TestCase):
    """
    Example requests against the Windows Agent ingestion endpoints
    (senior_project_app.views.agent_report / agent_heartbeat /
    agent_performance / agent_processes / agent_status).
 
    Each test POSTs a small sample payload — the kind of thing the
    Windows Agent would actually send — and then checks that
    /api/agent/status/ (and /agent/) reflect it back correctly.
 
    Run these with:
        python manage.py test senior_project_app
    """
 
    def test_agent_report_stores_and_reflects_data(self):
        sample_report = {
            "Hostname": "TEST-PC-01",
            "os_version": "Windows 11 Pro 23H2",
            "cpu": "Intel Core i7-12700K",
            "ram_gb": 32,
        }
 
        response = self.client.post(
            "/api/agent/report/",
            data=json.dumps(sample_report),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "received"})
 
        self.claim_machines()
 
        status_data = self.client.get("/api/agent/status/").json()
        self.assertTrue(status_data["report"]["has_data"])
        self.assertEqual(status_data["report"]["data"], sample_report)
 
    def test_agent_report_with_real_system_info_payload(self):
        # This mirrors the actual shape the Windows Agent sends: it's the
        # JSON.NET serialization of WindowsAgent.Models.SystemInfo, POSTed
        # once at agent startup via ApiClient.SendSystemInfoAsync().
        system_info_payload = {
            "Hostname": "FRANKYSLAPTOP",
            "WindowsVersion": "Windows 11 Home 25H2 (Build 26200)",
            "CpuModel": "Intel(R) Core(TM) i7-10700K CPU @ 3.80GHz",
            "CpuCores": 8,
            "TotalRamGb": 15.92,
            "Drives": [
                {"DriveLetter": "C:\\", "TotalGb": 476.94, "FreeGb": 128.31},
                {"DriveLetter": "D:\\", "TotalGb": 931.51, "FreeGb": 500.02},
            ],
            "IpAddress": "192.168.1.25",
            "UptimeHours": 37.5,
            "LoggedInUser": "fjiza",
            "NetworkAdapter": "Ethernet",
            "MacAddress": "00-15-5D-12-34-56",
        }
 
        response = self.client.post(
            "/api/agent/report/",
            data=json.dumps(system_info_payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "received"})
 
        # /api/agent/status/ should hand this back exactly as posted.
        self.claim_machines()
        status_data = self.client.get("/api/agent/status/").json()
        self.assertTrue(status_data["report"]["has_data"])
        self.assertEqual(status_data["report"]["data"], system_info_payload)
        self.assertEqual(status_data["report"]["data"]["Hostname"], "FRANKYSLAPTOP")
        self.assertEqual(len(status_data["report"]["data"]["Drives"]), 2)
 
        # /agent/ should render it too.
        report_page = self.client.get("/agent/")
        self.assertEqual(report_page.status_code, 200)
        self.assertContains(report_page, "FRANKYSLAPTOP")
 
    def test_agent_heartbeat_stores_and_reflects_data(self):
        sample_heartbeat = {
            "Hostname": "TEST-PC-01",
            "status": "online",
            "uptime_seconds": 3600,
        }
 
        response = self.client.post(
            "/api/agent/heartbeat/",
            data=json.dumps(sample_heartbeat),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
 
        self.claim_machines()
 
        status_data = self.client.get("/api/agent/status/").json()
        self.assertTrue(status_data["heartbeat"]["has_data"])
        self.assertEqual(status_data["heartbeat"]["data"], sample_heartbeat)
 
    def test_agent_performance_stores_and_reflects_data(self):
        sample_performance = {
            "Hostname": "TEST-PC-01",
            "cpu_percent": 42.5,
            "memory_percent": 63.1,
            "disk_percent": 78.0,
        }
 
        response = self.client.post(
            "/api/agent/performance/",
            data=json.dumps(sample_performance),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
 
        self.claim_machines()
 
        status_data = self.client.get("/api/agent/status/").json()
        self.assertTrue(status_data["performance"]["has_data"])
        self.assertEqual(status_data["performance"]["data"], sample_performance)
 
    def test_agent_processes_stores_and_reflects_data(self):
        sample_processes = {
            "Hostname": "TEST-PC-01",
            "processes": [
                {"pid": 1234, "name": "chrome.exe", "memory_mb": 512},
                {"pid": 5678, "name": "explorer.exe", "memory_mb": 128},
            ],
        }
 
        response = self.client.post(
            "/api/agent/processes/",
            data=json.dumps(sample_processes),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
 
        self.claim_machines()
 
        status_data = self.client.get("/api/agent/status/").json()
        self.assertTrue(status_data["processes"]["has_data"])
        self.assertEqual(status_data["processes"]["data"], sample_processes)
 
    def test_agent_status_shape_when_nothing_posted_yet(self):
        # Guards the JSON shape agent_status always returns, independent
        # of whatever other tests in this run have already posted.
        status_data = self.client.get("/api/agent/status/").json()
        for key in ("report", "heartbeat", "performance", "processes"):
            self.assertIn(key, status_data)
            self.assertIn("has_data", status_data[key])
            self.assertIn("data", status_data[key])
 
    def test_agent_endpoints_reject_get(self):
        for url in (
            "/api/agent/report/",
            "/api/agent/heartbeat/",
            "/api/agent/performance/",
            "/api/agent/processes/",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 405, msg=f"{url} should reject GET")
 
    def test_agent_report_rejects_invalid_json(self):
        response = self.client.post(
            "/api/agent/report/",
            data="not valid json",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
 
    def test_view_report_renders_after_data_posted(self):
        sample_report = {"Hostname": "TEST-PC-01", "os_version": "Windows 11 Pro"}
        self.client.post(
            "/api/agent/report/",
            data=json.dumps(sample_report),
            content_type="application/json",
        )
        self.claim_machines()

        response = self.client.get("/agent/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TEST-PC-01")
 
 
class MultipleComputerTests(LoggedInClientMixin, TestCase):
    """
    Several agents reporting at once must each keep their own data.

    Before per-machine storage, every agent wrote into one shared slot per
    endpoint, so the second machine to report replaced the first.
    """

    def post_json(self, url, payload):
        return self.client.post(url, data=json.dumps(payload), content_type="application/json")

    def test_two_computers_do_not_overwrite_each_other(self):
        self.post_json("/api/agent/performance/", {"Hostname": "PC-A", "CpuUsagePercent": 12.5})
        self.post_json("/api/agent/performance/", {"Hostname": "PC-B", "CpuUsagePercent": 87.0})

        self.claim_machines()

        pc_a = self.client.get("/api/agent/status/?hostname=PC-A").json()
        pc_b = self.client.get("/api/agent/status/?hostname=PC-B").json()
        self.assertEqual(pc_a["performance"]["data"]["CpuUsagePercent"], 12.5)
        self.assertEqual(pc_b["performance"]["data"]["CpuUsagePercent"], 87.0)

    def test_new_payload_replaces_only_that_computers_data(self):
        self.post_json("/api/agent/performance/", {"Hostname": "PC-A", "CpuUsagePercent": 12.5})
        self.post_json("/api/agent/performance/", {"Hostname": "PC-B", "CpuUsagePercent": 87.0})
        self.post_json("/api/agent/performance/", {"Hostname": "PC-A", "CpuUsagePercent": 55.0})

        self.claim_machines()

        pc_a = self.client.get("/api/agent/status/?hostname=PC-A").json()
        pc_b = self.client.get("/api/agent/status/?hostname=PC-B").json()
        self.assertEqual(pc_a["performance"]["data"]["CpuUsagePercent"], 55.0)
        self.assertEqual(pc_b["performance"]["data"]["CpuUsagePercent"], 87.0)
        self.assertEqual(Computer.objects.count(), 2)

    def test_computers_endpoint_lists_every_machine(self):
        self.post_json("/api/agent/report/", {"Hostname": "PC-B", "WindowsVersion": "Windows 11 Pro"})
        self.post_json("/api/agent/report/", {"Hostname": "PC-A", "WindowsVersion": "Windows 10 Home"})

        self.claim_machines()

        computers = self.client.get("/api/agent/computers/").json()["computers"]
        self.assertEqual([c["hostname"] for c in computers], ["PC-A", "PC-B"])
        self.assertEqual(computers[0]["report"]["WindowsVersion"], "Windows 10 Home")
        self.assertIsNotNone(computers[0]["last_seen"])

    def test_payload_without_hostname_is_rejected(self):
        response = self.post_json("/api/agent/performance/", {"CpuUsagePercent": 12.5})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Computer.objects.count(), 0)

    def test_status_for_unknown_hostname_returns_404(self):
        response = self.client.get("/api/agent/status/?hostname=NOT-A-PC")
        self.assertEqual(response.status_code, 404)

    def test_status_without_hostname_returns_most_recent_computer(self):
        # last_seen is set directly rather than relying on two requests
        # landing at measurably different times.
        now = timezone.now()
        Computer.objects.create(hostname="NEWER-PC", owner=self.user, last_seen=now, latest_heartbeat={"Hostname": "NEWER-PC"})
        Computer.objects.create(
            hostname="OLDER-PC",
            owner=self.user,
            last_seen=now - timedelta(minutes=5),
            latest_heartbeat={"Hostname": "OLDER-PC"},
        )

        status_data = self.client.get("/api/agent/status/").json()
        self.assertEqual(status_data["hostname"], "NEWER-PC")


class OnlineStatusTests(LoggedInClientMixin, TestCase):
    """A machine is online while its agent keeps reporting, and offline once it stops."""

    def make(self, hostname, seconds_ago):
        last_seen = None if seconds_ago is None else timezone.now() - timedelta(seconds=seconds_ago)
        return Computer.objects.create(hostname=hostname, owner=self.user, last_seen=last_seen)

    def test_recent_report_is_online(self):
        self.assertTrue(self.make("PC-A", 5).is_online)

    @override_settings(AGENT_OFFLINE_AFTER_SECONDS=30)
    def test_online_up_to_the_threshold_then_offline(self):
        self.assertTrue(self.make("PC-A", 29).is_online)
        self.assertFalse(self.make("PC-B", 31).is_online)

    def test_never_reported_is_offline(self):
        self.assertFalse(self.make("PC-A", None).is_online)

    def test_computers_endpoint_reports_online(self):
        self.make("PC-A", 5)
        self.make("PC-B", 600)
        computers = self.client.get("/api/agent/computers/").json()["computers"]
        self.assertEqual({c["hostname"]: c["online"] for c in computers}, {"PC-A": True, "PC-B": False})

    def test_status_endpoint_reports_online(self):
        self.make("PC-A", 600)
        self.assertFalse(self.client.get("/api/agent/status/?hostname=PC-A").json()["online"])

    def test_status_with_no_machines_reports_offline(self):
        self.assertFalse(self.client.get("/api/agent/status/").json()["online"])

    def test_agent_report_brings_machine_online(self):
        self.make("PC-A", 600)
        self.client.post("/api/agent/heartbeat/", data=json.dumps({"Hostname": "PC-A", "Timestamp": "x"}),
                         content_type="application/json")
        self.assertTrue(Computer.objects.get(hostname="PC-A").is_online)


class PageViewSmokeTests(TestCase):
    """Basic checks that the main (non-API) pages still render without errors."""
 
    def test_home_page_loads(self):
        self.assertEqual(self.client.get("/").status_code, 200)
 
    def test_login_page_loads(self):
        self.assertEqual(self.client.get("/login/").status_code, 200)
 
    def test_plans_page_loads(self):
        self.assertEqual(self.client.get("/plans/").status_code, 200)
 
    def test_about_page_loads(self):
        self.assertEqual(self.client.get("/aboutus/").status_code, 200)
 
    def test_register_page_loads(self):
        self.assertEqual(self.client.get("/register/").status_code, 200)

    def test_dashboard_page_loads(self):
        self.client.force_login(get_user_model().objects.create_user("u@example.com", "u@example.com", "pw-12345!"))
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)

    # def test_devices_page_loads(self):
    #     self.client.force_login(get_user_model().objects.create_user("u@example.com", "u@example.com", "pw-12345!"))
    #     self.assertEqual(self.client.get("/devices/").status_code, 200)


class LoginRequiredTests(TestCase):
    """Dashboard pages and the API behind them need a login; the agent does not."""
    #, "/connected-devices/"
    PROTECTED_PAGES = ("/dashboard/", "/device-details-PC-1/", "/device-ind/", "/add-device/")

    def test_protected_pages_send_visitors_to_login(self):
        for url in self.PROTECTED_PAGES:
            response = self.client.get(url)
            self.assertRedirects(
                response, f"/login/?next={url}", fetch_redirect_response=False, msg_prefix=url,
            )

    def test_dashboard_api_answers_401_json_when_logged_out(self):
        for url in ("/api/agent/status/", "/api/agent/computers/"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 401, msg=url)
            self.assertEqual(response.json(), {"error": "Login required"})

    def test_logged_out_visitor_cannot_read_machine_data(self):
        Computer.objects.create(hostname="LAB-PC-01", latest_report={"Hostname": "LAB-PC-01"})
        self.assertNotContains(self.client.get("/api/agent/computers/"), "LAB-PC-01", status_code=401)

    def test_agent_can_still_post_without_logging_in(self):
        # The agent has no session. Requiring a login here would cut every
        # machine off until agent tokens exist.
        for url in ("/api/agent/report/", "/api/agent/heartbeat/", "/api/agent/performance/"):
            response = self.client.post(url, data=json.dumps({"Hostname": "LAB-PC-01"}), content_type="application/json")
            self.assertEqual(response.status_code, 200, msg=url)
        self.assertTrue(Computer.objects.filter(hostname="LAB-PC-01").exists())


class LoginTests(TestCase):
    """The login page signs people in by email, and logout signs them out."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="ana@example.com", email="ana@example.com", password="correct-horse-42",
        )

    def log_in(self, username="ana@example.com", password="correct-horse-42", **extra):
        return self.client.post("/login/", {"username": username, "password": password, **extra})

    def assertLoggedIn(self):
        self.assertEqual(self.client.session.get("_auth_user_id"), str(self.user.pk))

    def assertLoggedOut(self):
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_page_has_a_submittable_form(self):
        response = self.client.get("/login/")
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_correct_login_goes_to_dashboard(self):
        response = self.log_in()
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)
        self.assertLoggedIn()

    def test_email_is_matched_without_regard_to_case(self):
        self.log_in(username="Ana@Example.COM")
        self.assertLoggedIn()

    def test_plain_username_still_works(self):
        # Superusers made with createsuperuser often have a plain username.
        get_user_model().objects.create_superuser("luis", "luis@example.com", "admin-pass-99")
        response = self.log_in(username="luis", password="admin-pass-99")
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

    def test_wrong_password_stays_on_page_with_error(self):
        response = self.log_in(password="wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Incorrect email or password.")
        self.assertLoggedOut()

    def test_unknown_email_is_rejected(self):
        response = self.log_in(username="nobody@example.com")
        self.assertContains(response, "Incorrect email or password.")
        self.assertLoggedOut()

    def test_inactive_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.log_in()
        self.assertLoggedOut()

    def test_login_returns_to_next_page(self):
        #devices
        response = self.log_in(next="/add-device/")
        self.assertRedirects(response, "/add-device/", fetch_redirect_response=False)

    def test_login_ignores_offsite_next(self):
        response = self.log_in(next="https://evil.example.com/")
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

    def test_without_remember_me_session_ends_with_browser(self):
        self.log_in()
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_remember_me_keeps_session_after_browser_closes(self):
        self.log_in(remember="on")
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_logged_in_user_skips_login_page(self):
        self.client.force_login(self.user)
        response = self.client.get("/login/")
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

    def test_logout_signs_out_and_goes_home(self):
        self.client.force_login(self.user)
        response = self.client.post("/logout/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertLoggedOut()

    def test_logout_rejects_get(self):
        # A GET logout could be triggered by any link or <img> on another site.
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.assertLoggedIn()

    def test_navbar_shows_logout_when_logged_in(self):
        self.assertNotContains(self.client.get("/"), 'action="/logout/"')
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/"), 'action="/logout/"')


class RegisterTests(TestCase):
    """Anyone can create an account; the email address becomes the username."""

    def register(self, **overrides):
        data = {
            "full_name": "Ana Lopez",
            "email": "ana@example.com",
            "password": "correct-horse-42",
            "terms": "on",
            **overrides,
        }
        return self.client.post("/register/", data)

    def test_register_page_shows_the_form(self):
        # The form once sat outside {% block content %}, which Django drops,
        # so the page rendered without it.
        response = self.client.get("/register/")
        self.assertContains(response, 'id="signupForm"')
        self.assertContains(response, 'name="email"')

    def test_register_creates_account_and_logs_in(self):
        response = self.register()
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

        user = get_user_model().objects.get()
        self.assertEqual(user.username, "ana@example.com")
        self.assertEqual(user.email, "ana@example.com")
        self.assertEqual((user.first_name, user.last_name), ("Ana", "Lopez"))
        self.assertTrue(user.check_password("correct-horse-42"))
        self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))

    def test_new_account_can_log_in_again(self):
        self.register()
        self.client.post("/logout/")
        response = self.client.post("/login/", {"username": "ana@example.com", "password": "correct-horse-42"})
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)

    def test_email_is_stored_lowercase(self):
        self.register(email="Ana@Example.COM")
        self.assertEqual(get_user_model().objects.get().username, "ana@example.com")

    def test_full_name_splits_at_first_space(self):
        self.register(full_name="Ana Maria Lopez")
        user = get_user_model().objects.get()
        self.assertEqual((user.first_name, user.last_name), ("Ana", "Maria Lopez"))

    def test_duplicate_email_is_rejected_regardless_of_case(self):
        self.register()
        self.client.post("/logout/")
        response = self.register(email="ANA@example.com")
        self.assertContains(response, "An account with this email already exists.")
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_weak_password_is_rejected(self):
        response = self.register(password="12345678")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "is-invalid")
        self.assertFalse(get_user_model().objects.exists())

    def test_password_resembling_the_email_is_rejected(self):
        response = self.register(email="analopez@example.com", password="analopez1")
        self.assertContains(response, "too similar")
        self.assertFalse(get_user_model().objects.exists())

    def test_terms_must_be_accepted(self):
        data = {"full_name": "Ana Lopez", "email": "ana@example.com", "password": "correct-horse-42"}
        response = self.client.post("/register/", data)
        self.assertContains(response, "You must agree to the terms")
        self.assertFalse(get_user_model().objects.exists())

    def test_password_is_not_echoed_back_after_an_error(self):
        response = self.register(email="not-an-email", password="secret-value-77")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "secret-value-77")
        self.assertContains(response, 'value="Ana Lopez"')

    def test_logged_in_user_skips_register_page(self):
        user = get_user_model().objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")
        self.client.force_login(user)
        response = self.client.get("/register/")
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)


class ProfileTests(TestCase):
    """The profile page saves a new first and last name."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "ana@example.com", "ana@example.com", "correct-horse-42", first_name="Ana", last_name="Lopez",
        )
        self.client.force_login(self.user)

    def test_new_name_is_saved(self):
        response = self.client.post(
            "/profile/", {"action": "update_info", "first_name": "Maria", "last_name": "Garcia"},
        )
        self.assertRedirects(response, "/profile/", fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name), ("Maria", "Garcia"))

    def test_empty_name_is_rejected(self):
        self.client.post("/profile/", {"action": "update_info", "first_name": "", "last_name": "Garcia"})
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name), ("Ana", "Lopez"))


class OwnershipTests(TestCase):
    """Each account sees only its own machines, superusers included."""

    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.bo = User.objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")
        now = timezone.now()
        Computer.objects.create(
            hostname="ANA-PC", owner=self.ana, last_seen=now - timedelta(minutes=5),
            latest_report={"Hostname": "ANA-PC"},
        )
        # Bo's machine reported more recently than Ana's.
        Computer.objects.create(
            hostname="BO-PC", owner=self.bo, last_seen=now,
            latest_report={"Hostname": "BO-PC"},
        )
        # An agent that has reported but hasn't been given an owner yet.
        Computer.objects.create(hostname="UNOWNED-PC", last_seen=now, latest_report={"Hostname": "UNOWNED-PC"})

    def listed_hostnames(self):
        return [c["hostname"] for c in self.client.get("/api/agent/computers/").json()["computers"]]

    def test_user_lists_only_their_own_machines(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.listed_hostnames(), ["ANA-PC"])

    def test_user_cannot_read_another_accounts_machine(self):
        self.client.force_login(self.ana)
        response = self.client.get("/api/agent/status/?hostname=BO-PC")
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, "BO-PC", status_code=404)

    def test_other_accounts_machine_looks_the_same_as_a_missing_one(self):
        self.client.force_login(self.ana)
        not_yours = self.client.get("/api/agent/status/?hostname=BO-PC")
        missing = self.client.get("/api/agent/status/?hostname=NO-SUCH-PC")
        self.assertEqual(not_yours.json(), missing.json())

    def test_user_can_read_their_own_machine(self):
        self.client.force_login(self.ana)
        data = self.client.get("/api/agent/status/?hostname=ANA-PC").json()
        self.assertEqual(data["hostname"], "ANA-PC")
        self.assertTrue(data["report"]["has_data"])

    def test_status_fallback_picks_users_own_most_recent_machine(self):
        # BO-PC and UNOWNED-PC checked in more recently, but Ana can't see them.
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get("/api/agent/status/").json()["hostname"], "ANA-PC")

    def test_unowned_machines_are_hidden_from_regular_users(self):
        self.client.force_login(self.bo)
        self.assertNotIn("UNOWNED-PC", self.listed_hostnames())
        self.assertEqual(self.client.get("/api/agent/status/?hostname=UNOWNED-PC").status_code, 404)

    def test_new_account_sees_no_machines(self):
        newcomer = get_user_model().objects.create_user("cy@example.com", "cy@example.com", "correct-horse-42")
        self.client.force_login(newcomer)
        self.assertEqual(self.listed_hostnames(), [])
        data = self.client.get("/api/agent/status/").json()
        self.assertIsNone(data["hostname"])
        self.assertFalse(data["report"]["has_data"])

    def test_superuser_sees_only_their_own_machines(self):
        # Admins look at other accounts' machines in /admin/, not the dashboard.
        admin = get_user_model().objects.create_superuser("root", "root@example.com", "admin-pass-99")
        Computer.objects.create(hostname="ADMIN-PC", owner=admin)
        self.client.force_login(admin)
        self.assertEqual(self.listed_hostnames(), ["ADMIN-PC"])
        self.assertEqual(self.client.get("/api/agent/status/?hostname=BO-PC").status_code, 404)
        self.assertEqual(self.client.get("/api/agent/status/?hostname=UNOWNED-PC").status_code, 404)

    def test_agent_report_keeps_the_machines_owner(self):
        # The agent doesn't know about accounts, so its posts must never
        # change or clear who a machine belongs to.
        self.client.post(
            "/api/agent/heartbeat/",
            data=json.dumps({"Hostname": "ANA-PC", "status": "online"}),
            content_type="application/json",
        )
        computer = Computer.objects.get(hostname="ANA-PC")
        self.assertEqual(computer.owner, self.ana)
        self.assertEqual(computer.latest_heartbeat["status"], "online")

    def test_report_page_lists_only_your_machines(self):
        self.client.force_login(self.ana)
        page = self.client.get("/agent/")
        self.assertContains(page, "ANA-PC")
        self.assertNotContains(page, "BO-PC")
        self.assertNotContains(page, "UNOWNED-PC")

    def queue(self, **fields):
        data = {"command": "terminate_process", "pid": "4242", **fields}
        return self.client.post("/debug/queue-command/", data)

    def test_can_queue_a_command_on_your_own_machine(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.queue(hostname="ANA-PC").status_code, 200)
        command = Command.objects.get()
        self.assertEqual((command.computer.hostname, command.pid), ("ANA-PC", 4242))

    def test_cannot_queue_a_command_on_another_accounts_machine(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.queue(hostname="BO-PC").status_code, 404)
        self.assertEqual(self.queue(hostname="UNOWNED-PC").status_code, 404)
        self.assertFalse(Command.objects.exists())

    def test_queueing_for_an_unknown_or_missing_hostname_creates_nothing(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.queue(hostname="NOT-A-REAL-PC").status_code, 404)
        self.assertEqual(self.queue().status_code, 404)
        self.assertEqual(Computer.objects.count(), 3)
        self.assertFalse(Command.objects.exists())

    def test_service_command_rejects_a_name_the_machine_never_reported(self):
        self.client.force_login(self.ana)
        Computer.objects.filter(hostname="ANA-PC").update(
            latest_services={"Services": [{"Name": "Spooler", "DisplayName": "Print Spooler", "Status": "Running"}]},
        )
        response = self.queue(hostname="ANA-PC", command="stop_service", service_name="MadeUpService")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Command.objects.exists())

    def test_service_command_allows_a_reported_unprotected_service(self):
        self.client.force_login(self.ana)
        Computer.objects.filter(hostname="ANA-PC").update(
            latest_services={"Services": [{"Name": "Spooler", "DisplayName": "Print Spooler", "Status": "Running"}]},
        )
        response = self.queue(hostname="ANA-PC", command="stop_service", service_name="Spooler")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Command.objects.get().service_name, "Spooler")

    def test_service_command_rejects_a_protected_service_even_if_reported(self):
        # Reported doesn't mean safe - the agent reports every installed service, so a machine
        # legitimately "reporting" Windows Update must not be enough to let it be stopped.
        self.client.force_login(self.ana)
        Computer.objects.filter(hostname="ANA-PC").update(
            latest_services={"Services": [{"Name": "wuauserv", "DisplayName": "Windows Update", "Status": "Running"}]},
        )
        response = self.queue(hostname="ANA-PC", command="stop_service", service_name="wuauserv")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Command.objects.exists())

    def test_queue_command_ignores_offsite_next(self):
        self.client.force_login(self.ana)
        response = self.queue(hostname="ANA-PC", redirect="1", next="https://evil.example.com/")
        self.assertRedirects(response, "/agent/", fetch_redirect_response=False)

    def test_can_read_your_own_command_status(self):
        self.client.force_login(self.ana)
        self.queue(hostname="ANA-PC")
        command = Command.objects.get()
        response = self.client.get(f"/api/agent/commands/status/?queued_id={command.id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending")

    def test_cannot_read_another_accounts_command_status(self):
        self.client.force_login(self.ana)
        self.queue(hostname="ANA-PC")
        command = Command.objects.get()

        self.client.force_login(self.bo)
        response = self.client.get(f"/api/agent/commands/status/?queued_id={command.id}")
        self.assertEqual(response.status_code, 404)

    def test_deleting_an_account_deletes_its_machines(self):
        self.ana.delete()
        self.assertFalse(Computer.objects.filter(hostname="ANA-PC").exists())
        self.assertTrue(Computer.objects.filter(hostname="BO-PC").exists())


class MachineIdentityTests(TestCase):
    """Hostnames are unique per account, and a post without a token can't touch an enrolled machine."""

    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.bo = User.objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")

    def post_without_token(self, payload):
        return self.client.post("/api/agent/heartbeat/", data=json.dumps(payload), content_type="application/json")

    def test_two_accounts_can_each_have_the_same_hostname(self):
        Computer.objects.create(hostname="DESKTOP-1", owner=self.ana, token_hash="a" * 64)
        Computer.objects.create(hostname="DESKTOP-1", owner=self.bo, token_hash="b" * 64)
        self.assertEqual(Computer.objects.filter(hostname="DESKTOP-1").count(), 2)

    def test_one_account_cannot_have_the_same_hostname_twice(self):
        Computer.objects.create(hostname="DESKTOP-1", owner=self.ana, token_hash="a" * 64)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Computer.objects.create(hostname="DESKTOP-1", owner=self.ana, token_hash="b" * 64)

    def test_only_one_unenrolled_machine_per_hostname(self):
        # Unenrolled machines are found by hostname, so two would be ambiguous.
        Computer.objects.create(hostname="LAB-PC-01")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Computer.objects.create(hostname="LAB-PC-01", owner=self.ana)

    def test_post_without_token_never_changes_an_enrolled_machine(self):
        enrolled = Computer.objects.create(
            hostname="LAB-PC-01", owner=self.ana, token_hash="a" * 64, latest_heartbeat={"status": "real"},
        )
        response = self.post_without_token({"Hostname": "LAB-PC-01", "status": "spoofed"})
        self.assertEqual(response.status_code, 200)

        enrolled.refresh_from_db()
        self.assertEqual(enrolled.latest_heartbeat, {"status": "real"})
        # The post went to a separate, unowned machine that nobody's dashboard shows.
        stray = Computer.objects.get(hostname="LAB-PC-01", token_hash=None)
        self.assertIsNone(stray.owner)

    def test_post_without_token_still_updates_an_unenrolled_machine(self):
        # How an owner assigned in /admin/ keeps getting data until the agent enrolls.
        machine = Computer.objects.create(hostname="LAB-PC-01", owner=self.ana)
        self.post_without_token({"Hostname": "LAB-PC-01", "status": "online"})
        machine.refresh_from_db()
        self.assertEqual(machine.latest_heartbeat["status"], "online")
        self.assertEqual(Computer.objects.count(), 1)


class EnrollmentTests(TestCase):
    """An enrollment code from the Add device page buys an agent its device token."""

    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.bo = User.objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")

    def enroll(self, code, hostname="LAB-PC-01"):
        payload = {"EnrollmentCode": code, "Hostname": hostname}
        return self.client.post("/api/agent/enroll/", data=json.dumps(payload), content_type="application/json")

    def test_new_code_is_short_readable_and_expires_in_15_minutes(self):
        enrollment = create_enrollment_code(self.ana)
        self.assertEqual(len(enrollment.code), CODE_LENGTH)
        self.assertTrue(set(enrollment.code) <= set(CODE_ALPHABET))
        lifetime = enrollment.expires_at - timezone.now()
        self.assertTrue(timedelta(minutes=14) < lifetime <= timedelta(minutes=15))

    def test_codes_can_be_typed_loosely(self):
        self.assertEqual(normalize_code("k7qf-2m9p"), "K7QF2M9P")
        self.assertEqual(normalize_code(" K7QF 2M9P "), "K7QF2M9P")
        self.assertEqual(format_code("K7QF2M9P"), "K7QF-2M9P")

    def test_enrolling_returns_a_token_and_joins_the_codes_account(self):
        enrollment = create_enrollment_code(self.ana)
        response = self.enroll(format_code(enrollment.code).lower())
        self.assertEqual(response.status_code, 200)
        token = response.json()["DeviceToken"]
        self.assertEqual(response.json()["Hostname"], "LAB-PC-01")

        computer = Computer.objects.get(hostname="LAB-PC-01")
        self.assertEqual(computer.owner, self.ana)
        self.assertTrue(computer.is_enrolled)
        # Only the hash is kept.
        self.assertEqual(computer.token_hash, hash_token(token))
        self.assertNotIn(token, json.dumps(list(Computer.objects.values()), default=str))

        enrollment.refresh_from_db()
        self.assertIsNotNone(enrollment.used_at)
        self.assertEqual(enrollment.computer, computer)

    def test_a_code_works_only_once(self):
        code = create_enrollment_code(self.ana).code
        self.assertEqual(self.enroll(code).status_code, 200)
        response = self.enroll(code, hostname="SECOND-PC")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Computer.objects.filter(hostname="SECOND-PC").exists())

    def test_expired_code_is_rejected(self):
        enrollment = create_enrollment_code(self.ana)
        EnrollmentCode.objects.filter(pk=enrollment.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.enroll(enrollment.code).status_code, 403)
        self.assertFalse(Computer.objects.exists())

    def test_unknown_code_is_rejected_the_same_way(self):
        response = self.enroll("ZZZZ-ZZZZ")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"error": "Invalid or expired enrollment code"})

    def test_bad_requests(self):
        self.assertEqual(self.client.get("/api/agent/enroll/").status_code, 405)
        bad_json = self.client.post("/api/agent/enroll/", data="not json", content_type="application/json")
        self.assertEqual(bad_json.status_code, 400)
        code = create_enrollment_code(self.ana).code
        self.assertEqual(self.enroll(code, hostname="   ").status_code, 400)
        missing = self.client.post(
            "/api/agent/enroll/", data=json.dumps({"Hostname": "LAB-PC-01"}), content_type="application/json",
        )
        self.assertEqual(missing.status_code, 400)
        # A rejected request doesn't use the code up.
        self.assertEqual(self.enroll(code).status_code, 200)

    def test_re_enrolling_keeps_the_machine_and_replaces_its_token(self):
        first = self.enroll(create_enrollment_code(self.ana).code).json()["DeviceToken"]
        second = self.enroll(create_enrollment_code(self.ana).code).json()["DeviceToken"]
        self.assertNotEqual(first, second)
        self.assertEqual(Computer.objects.filter(hostname="LAB-PC-01").count(), 1)
        self.assertEqual(Computer.objects.get().token_hash, hash_token(second))

    def test_enrolling_never_takes_over_another_accounts_machine(self):
        bos = Computer.objects.create(hostname="LAB-PC-01", owner=self.bo, latest_report={"from": "bo"})
        self.enroll(create_enrollment_code(self.ana).code)
        bos.refresh_from_db()
        self.assertEqual((bos.owner, bos.token_hash, bos.latest_report), (self.bo, None, {"from": "bo"}))
        self.assertTrue(Computer.objects.filter(hostname="LAB-PC-01", owner=self.ana).exists())

    def test_enrolling_never_takes_over_an_unowned_machine(self):
        stray = Computer.objects.create(hostname="LAB-PC-01", latest_report={"from": "old agent"})
        self.enroll(create_enrollment_code(self.ana).code)
        stray.refresh_from_db()
        self.assertEqual((stray.owner, stray.token_hash), (None, None))
        self.assertEqual(Computer.objects.filter(hostname="LAB-PC-01").count(), 2)

    def test_enrolling_picks_up_your_own_unenrolled_machine(self):
        # e.g. one an admin assigned to you before the agent supported enrollment.
        mine = Computer.objects.create(hostname="LAB-PC-01", owner=self.ana, latest_report={"kept": True})
        self.enroll(create_enrollment_code(self.ana).code)
        mine.refresh_from_db()
        self.assertTrue(mine.is_enrolled)
        self.assertEqual(mine.latest_report, {"kept": True})
        self.assertEqual(Computer.objects.count(), 1)

    def test_deleting_an_account_deletes_its_codes(self):
        create_enrollment_code(self.ana)
        self.ana.delete()
        self.assertFalse(EnrollmentCode.objects.exists())


class AgentTokenTests(TestCase):
    """The agent_token decorator works out which enrolled machine is calling."""

    def setUp(self):
        owner = get_user_model().objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.computer = Computer.objects.create(
            hostname="LAB-PC-01", owner=owner, token_hash=hash_token("good-token"),
        )
        self.view = agent_token(
            lambda request: JsonResponse({"computer": getattr(request.agent_computer, "pk", None)})
        )
        self.factory = RequestFactory()

    def call(self, authorization=None):
        headers = {"HTTP_AUTHORIZATION": authorization} if authorization is not None else {}
        return self.view(self.factory.post("/api/agent/heartbeat/", **headers))

    def test_valid_token_identifies_the_machine(self):
        response = self.call("Token good-token")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {"computer": self.computer.pk})

    def test_unknown_token_is_rejected(self):
        response = self.call("Token not-a-real-token")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Token")

    def test_malformed_header_is_rejected(self):
        for header in ("Bearer good-token", "Token", "Token   ", "good-token", ""):
            self.assertEqual(self.call(header).status_code, 401, msg=repr(header))

    def test_no_header_falls_back_while_tokens_are_optional(self):
        response = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {"computer": None})

    @override_settings(AGENT_TOKEN_REQUIRED=True)
    def test_no_header_is_rejected_once_tokens_are_required(self):
        self.assertEqual(self.call().status_code, 401)
        self.assertEqual(self.call("Token good-token").status_code, 200)


class SnapshotWithTokenTests(TestCase):
    """A token-identified report goes to that machine, whatever Hostname it claims."""

    def test_report_goes_to_the_tokens_machine(self):
        owner = get_user_model().objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        computer = Computer.objects.create(hostname="LAB-PC-01", owner=owner, token_hash=hash_token("t"))
        self.assertTrue(_save_snapshot({"Hostname": "SOMETHING-ELSE", "Cpu": 5}, "latest_performance", computer))
        computer.refresh_from_db()
        self.assertEqual(computer.latest_performance, {"Hostname": "SOMETHING-ELSE", "Cpu": 5})
        self.assertIsNotNone(computer.last_seen)
        self.assertEqual(Computer.objects.count(), 1)

    def test_payload_must_be_a_json_object(self):
        self.assertFalse(_save_snapshot(["not", "an", "object"], "latest_report"))


class AddDevicePageTests(TestCase):
    """Users get enrollment codes and remove their machines on /add-device/."""

    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.bo = User.objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")
        self.client.force_login(self.ana)

    def test_no_code_until_one_is_generated(self):
        page = self.client.get("/add-device/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'id="enrollmentCode"')
        self.assertContains(page, "Generate a code")

    def test_generating_shows_the_code(self):
        response = self.client.post("/add-device/")
        self.assertRedirects(response, "/add-device/")
        code = EnrollmentCode.objects.get(owner=self.ana)
        page = self.client.get("/add-device/")
        self.assertContains(page, format_code(code.code))
        self.assertContains(page, "Works once.")

    def test_another_accounts_code_is_never_shown(self):
        bos = create_enrollment_code(self.bo)
        self.assertNotContains(self.client.get("/add-device/"), format_code(bos.code))

    def test_used_or_expired_codes_are_not_shown(self):
        used = create_enrollment_code(self.ana)
        used.used_at = timezone.now()
        used.save()
        expired = create_enrollment_code(self.ana)
        expired.expires_at = timezone.now() - timedelta(seconds=1)
        expired.save()
        page = self.client.get("/add-device/")
        self.assertNotContains(page, 'id="enrollmentCode"')

    def test_lists_only_your_devices(self):
        Computer.objects.create(hostname="ANA-PC", owner=self.ana, token_hash=hash_token("a"))
        Computer.objects.create(hostname="BO-PC", owner=self.bo, token_hash=hash_token("b"))
        page = self.client.get("/add-device/")
        self.assertContains(page, "ANA-PC")
        self.assertContains(page, "Enrolled")
        self.assertNotContains(page, "BO-PC")

    def test_remove_deletes_your_device(self):
        mine = Computer.objects.create(hostname="ANA-PC", owner=self.ana, token_hash=hash_token("a"))
        response = self.client.post(f"/devices/{mine.pk}/remove/")
        self.assertRedirects(response, "/add-device/")
        self.assertFalse(Computer.objects.filter(pk=mine.pk).exists())

    def test_cannot_remove_another_accounts_device(self):
        bos = Computer.objects.create(hostname="BO-PC", owner=self.bo, token_hash=hash_token("b"))
        self.assertEqual(self.client.post(f"/devices/{bos.pk}/remove/").status_code, 404)
        self.assertTrue(Computer.objects.filter(pk=bos.pk).exists())

    def test_remove_needs_a_post_and_a_login(self):
        mine = Computer.objects.create(hostname="ANA-PC", owner=self.ana)
        self.assertEqual(self.client.get(f"/devices/{mine.pk}/remove/").status_code, 405)
        self.client.logout()
        response = self.client.post(f"/devices/{mine.pk}/remove/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.assertTrue(Computer.objects.filter(pk=mine.pk).exists())

    def test_full_flow_code_from_page_enrolls_agent(self):
        self.client.post("/add-device/")
        code = EnrollmentCode.objects.get(owner=self.ana).code
        response = self.client.post(
            "/api/agent/enroll/",
            data=json.dumps({"EnrollmentCode": format_code(code), "Hostname": "NEW-PC"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        page = self.client.get("/add-device/")
        self.assertContains(page, "NEW-PC")
        # The used code is no longer offered.
        self.assertNotContains(page, 'id="enrollmentCode"')


class EnrolledAgentTests(TestCase):
    """The agent endpoints, called the way an enrolled agent calls them."""

    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana@example.com", "ana@example.com", "correct-horse-42")
        self.bo = User.objects.create_user("bo@example.com", "bo@example.com", "correct-horse-42")
        self.token = self.enroll(self.ana, "ANA-PC")
        self.ana_pc = Computer.objects.get(owner=self.ana, hostname="ANA-PC")
        self.bo_token = self.enroll(self.bo, "BO-PC")
        self.bo_pc = Computer.objects.get(owner=self.bo, hostname="BO-PC")

    def enroll(self, user, hostname):
        code = create_enrollment_code(user).code
        response = self.client.post(
            "/api/agent/enroll/",
            data=json.dumps({"EnrollmentCode": code, "Hostname": hostname}),
            content_type="application/json",
        )
        return response.json()["DeviceToken"]

    def agent_post(self, url, payload, token=None):
        headers = {"HTTP_AUTHORIZATION": f"Token {token}"} if token else {}
        return self.client.post(url, data=json.dumps(payload), content_type="application/json", **headers)

    def test_report_with_token_reaches_the_owners_dashboard(self):
        response = self.agent_post("/api/agent/performance/", {"Hostname": "ANA-PC", "Cpu": 12}, self.token)
        self.assertEqual(response.status_code, 200)
        self.client.force_login(self.ana)
        status = self.client.get("/api/agent/status/?hostname=ANA-PC").json()
        self.assertEqual(status["performance"]["data"], {"Hostname": "ANA-PC", "Cpu": 12})

    def test_every_report_endpoint_accepts_the_token(self):
        for url in ("/api/agent/report/", "/api/agent/heartbeat/", "/api/agent/performance/",
                    "/api/agent/processes/", "/api/agent/services/"):
            self.assertEqual(self.agent_post(url, {"Hostname": "ANA-PC"}, self.token).status_code, 200, msg=url)
        self.ana_pc.refresh_from_db()
        self.assertTrue(all((self.ana_pc.latest_report, self.ana_pc.latest_heartbeat, self.ana_pc.latest_performance,
                             self.ana_pc.latest_processes, self.ana_pc.latest_services)))

    def test_a_token_cannot_write_to_another_machine_by_naming_it(self):
        self.agent_post("/api/agent/heartbeat/", {"Hostname": "BO-PC", "status": "spoofed"}, self.token)
        self.bo_pc.refresh_from_db()
        self.assertIsNone(self.bo_pc.latest_heartbeat)

    def test_unknown_token_is_rejected_and_stores_nothing(self):
        response = self.agent_post("/api/agent/heartbeat/", {"Hostname": "ANA-PC"}, "made-up-token")
        self.assertEqual(response.status_code, 401)
        self.ana_pc.refresh_from_db()
        self.assertIsNone(self.ana_pc.latest_heartbeat)

    def test_removed_machine_token_stops_working(self):
        self.client.force_login(self.ana)
        self.client.post(f"/devices/{self.ana_pc.pk}/remove/")
        response = self.agent_post("/api/agent/heartbeat/", {"Hostname": "ANA-PC"}, self.token)
        self.assertEqual(response.status_code, 401)

    @override_settings(AGENT_TOKEN_REQUIRED=True)
    def test_once_required_a_post_without_token_is_rejected(self):
        response = self.agent_post("/api/agent/heartbeat/", {"Hostname": "LAB-PC-09"})
        self.assertEqual(response.status_code, 401)
        self.assertFalse(Computer.objects.filter(hostname="LAB-PC-09").exists())
        self.assertEqual(self.agent_post("/api/agent/heartbeat/", {"Hostname": "ANA-PC"}, self.token).status_code, 200)

    def test_command_poll_returns_only_this_machines_commands(self):
        mine = Command.objects.create(computer=self.ana_pc, command="terminate_process", pid=1)
        Command.objects.create(computer=self.bo_pc, command="terminate_process", pid=2)
        response = self.client.get("/api/agent/commands/", HTTP_AUTHORIZATION=f"Token {self.token}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c["CommandId"] for c in response.json()], [mine.id])
        self.assertEqual(response.json()[0]["Hostname"], "ANA-PC")
        mine.refresh_from_db()
        self.assertEqual(mine.status, "sent")
        self.assertEqual(Command.objects.filter(status="pending").count(), 1)

    def test_poll_without_token_cannot_take_an_enrolled_machines_commands(self):
        command = Command.objects.create(computer=self.ana_pc, command="terminate_process", pid=1)
        response = self.client.get("/api/agent/commands/?hostname=ANA-PC")
        self.assertEqual(response.json(), [])
        command.refresh_from_db()
        self.assertEqual(command.status, "pending")

    def test_poll_without_token_still_works_for_unenrolled_machines(self):
        old = Computer.objects.create(hostname="OLD-AGENT-PC", owner=self.ana)
        command = Command.objects.create(computer=old, command="stop_service", service_name="Spooler")
        response = self.client.get("/api/agent/commands/?hostname=OLD-AGENT-PC")
        self.assertEqual([c["CommandId"] for c in response.json()], [command.id])

    def test_command_result_only_updates_this_machines_commands(self):
        bos = Command.objects.create(computer=self.bo_pc, command="terminate_process", pid=2, status="sent")
        result = {"CommandId": bos.id, "Status": "success", "Message": "forged"}
        self.agent_post("/api/agent/commands/result/", result, self.token)
        bos.refresh_from_db()
        self.assertEqual((bos.status, bos.message), ("sent", ""))

        self.agent_post("/api/agent/commands/result/", {**result, "Message": "done"}, self.bo_token)
        bos.refresh_from_db()
        self.assertEqual((bos.status, bos.message), ("success", "done"))
