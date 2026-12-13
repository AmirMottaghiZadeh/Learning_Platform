"""Simulated user journeys for the Pharmenta API and public site.

Every journey is a real HTTP request against the deployed services. Paid
provider calls and SMS are replaced by the backend's load-test mode, which
applies only to accounts whose username starts with LOADTEST_USER_PREFIX and
phones that start with LOADTEST_PHONE_PREFIX.

Sign-in is done once per account and the token is shared by every simulated
user of that account: a hundred users should not mean a hundred logins, and
the login throttle is per address, so a burst would otherwise fail almost
everyone. A 401 from any call drops the cached token and signs in again once.

Environment:
  LOCUST_HOST          API base URL
  SITE_HOST            public site base URL (defaults to LOCUST_HOST)
  LOCUST_ACCOUNTS      JSON list [{"username","password"}, ...]
  LOCUST_ACCOUNTS_FILE path to the same JSON when inline is too long
  LOADTEST_ASK_TIMEOUT seconds to wait for one smart-search job (default 90)
"""

import itertools
import json
import os
import random
import re
import threading
import time
import uuid

from locust import HttpUser, between, task

API_HOST = os.environ.get("LOCUST_HOST") or None
SITE_HOST = os.environ.get("SITE_HOST") or API_HOST
ASK_TIMEOUT = float(os.environ.get("LOADTEST_ASK_TIMEOUT", "90"))

QUESTIONS = [
    "دوز آسپرین در پیشگیری ثانویه سکته قلبی چقدر است؟",
    "درمان خط اول پرفشاری خون در بیمار دیابتی چیست؟",
    "مصرف متفورمین در نارسایی کلیه چه محدودیتی دارد؟",
    "آموکسی‌سیلین در بارداری بی‌خطر است؟",
    "عوارض مهم وارفارین و پایش INR چگونه است؟",
    "درمان تهوع و استفراغ بارداری چیست؟",
    "دوز استامینوفن در کودک ۱۰ کیلوگرمی چقدر است؟",
    "آیا مصرف لوزارتان در شیردهی مجاز است؟",
    "درمان پنومونی اکتسابی از جامعه در بزرگسالان چیست؟",
    "تداخل دارویی کلاریترومایسین با استاتین‌ها چگونه است؟",
    "درمان میگرن حاد در بزرگسالان چیست؟",
    "دوز انسولین در کتواسیدوز دیابتی چگونه تنظیم می‌شود؟",
    "ایبوپروفن در نارسایی قلبی چه خطری دارد؟",
    "درمان یبوست مزمن در سالمندان چیست؟",
    "مصرف سفتریاکسون در نوزادان چه محدودیتی دارد؟",
]

FALLBACK_DRUGS = ["metformin", "atorvastatin", "amoxicillin", "ibuprofen", "omeprazole"]
FALLBACK_CALCULATORS = ["bmi", "gfr"]
DRUG_LINK = re.compile(r'href="(?:https?://[^/"]+)?/drugs/([A-Za-z0-9_%\-]+)/?"')


def accounts():
    raw = os.environ.get("LOCUST_ACCOUNTS", "").strip()
    if not raw:
        path = os.environ.get("LOCUST_ACCOUNTS_FILE", "").strip()
        if path and os.path.exists(path):
            raw = open(path, encoding="utf-8").read()
    try:
        rows = json.loads(raw) if raw else []
    except ValueError:
        rows = []
    return [row for row in rows if isinstance(row, dict) and row.get("username") and row.get("password")]


ACCOUNTS = accounts()
# Reserved numbers for sign-up pressure. A single number is capped (resend
# gap, per-day and per-window limits), so requests rotate over a block of
# them; every one of them is suppressed by the backend's load-test mode.
PHONE_PREFIX = os.environ.get("LOADTEST_PHONE_PREFIX", "090000000")
PHONE_POOL = json.loads(os.environ.get("LOADTEST_PHONES", "[]") or "[]")
_phone_counter = itertools.count()
_phone_lock = threading.Lock()


def next_phone():
    if PHONE_POOL:
        return random.choice(PHONE_POOL)
    with _phone_lock:
        index = next(_phone_counter)
    return f"{PHONE_PREFIX}{index % 100:02d}"[:11]

# username -> access token, shared by every simulated user of that account.
_TOKENS = {}
_TOKENS_LOCK = threading.Lock()


def cached_token(username):
    with _TOKENS_LOCK:
        return _TOKENS.get(username, "")


def remember_token(username, token):
    with _TOKENS_LOCK:
        if token:
            _TOKENS[username] = token
        else:
            _TOKENS.pop(username, None)


class ApiUser(HttpUser):
    """A signed-in app user: smart search, wallet, quiz, progress, content."""

    host = API_HOST
    wait_time = between(1, 4)
    weight = 6

    def on_start(self):
        # Pin this class's host on the session itself: a value typed into the
        # Locust web UI (or a leftover --host) would otherwise send the
        # public-site journeys to the API host and turn every page into 404.
        if API_HOST:
            self.client.base_url = API_HOST.rstrip("/")
        self.token = ""
        self.account = random.choice(ACCOUNTS) if ACCOUNTS else None
        self.drug_slugs = list(FALLBACK_DRUGS)
        self.calculators = list(FALLBACK_CALCULATORS)
        if not self.account:
            return
        self._sign_in()
        if not self.token:
            return
        drugs = self._get_json("/api/v1/drugs/", "drug-list")
        rows = drugs.get("results") if isinstance(drugs, dict) else drugs
        if isinstance(rows, list):
            slugs = [row.get("slug") for row in rows if isinstance(row, dict) and row.get("slug")]
            if slugs:
                self.drug_slugs = slugs[:200]
        calculators = self._get_json("/api/v1/calculators/", "calculator-list")
        rows = calculators.get("results") if isinstance(calculators, dict) else calculators
        if isinstance(rows, list):
            slugs = [row.get("slug") for row in rows if isinstance(row, dict) and row.get("slug")]
            if slugs:
                self.calculators = slugs[:50]

    def _sign_in(self):
        username = self.account["username"]
        token = cached_token(username)
        if token:
            self._use(token)
            return
        with self.client.post("/api/v1/auth/login/", name="auth-login",
                              json={"username": username, "password": self.account["password"],
                                    "device_name": "locust"},
                              catch_response=True) as response:
            if response.status_code == 200:
                try:
                    token = response.json().get("access_token") or ""
                except ValueError:
                    token = ""
                if token:
                    remember_token(username, token)
                    self._use(token)
                    response.success()
                else:
                    response.failure("login returned no access_token")
            elif response.status_code == 429:
                # The per-address login throttle; raise it for a load test.
                response.success()
            else:
                # A wrong password or a disabled account must be visible.
                response.failure(f"login {response.status_code}")

    def _use(self, token):
        self.token = token
        self.client.headers.update({"Authorization": f"Bearer {token}"})

    def _api(self, method, path, **kwargs):
        """Call the API; on 401 sign in again once and retry."""
        name = kwargs.pop("name", path)
        response = self.client.request(method, path, name=name, **kwargs)
        if response.status_code == 401 and self.account:
            remember_token(self.account["username"], "")
            self._sign_in()
            if self.token:
                response = self.client.request(method, path, name=name, **kwargs)
        return response

    def _get_json(self, path, name):
        try:
            response = self._api("GET", path, name=name)
            return response.json() if response.status_code == 200 else {}
        except ValueError:
            return {}

    @task(4)
    def smart_search(self):
        if not self.token:
            return
        payload = {"question": random.choice(QUESTIONS), "model": "luna", "sources": ["uptodate"],
                   "request_id": f"locust-{uuid.uuid4().hex}"}
        with self.client.post("/api/v1/ai-lab/ask/", name="ai-lab-ask", json=payload,
                              catch_response=True) as response:
            if response.status_code in (402, 403, 429):
                # One active job per account, the hourly cap, the plan and the
                # wallet are expected outcomes under load, not defects.
                response.success()
                return
            if response.status_code != 202:
                response.failure(f"ask {response.status_code}")
                return
            try:
                job_id = response.json().get("job_id")
            except ValueError:
                job_id = None
        if not job_id:
            return
        deadline = time.monotonic() + ASK_TIMEOUT
        while time.monotonic() < deadline:
            time.sleep(1)
            response = self._api("GET", f"/api/v1/ai-lab/results/{job_id}/", name="ai-lab-result")
            if response.status_code != 200:
                return
            try:
                status = response.json().get("status")
            except ValueError:
                return
            if status in {"complete", "failed"}:
                return

    @task(2)
    def wallet(self):
        if self.token:
            self._api("GET", "/api/v1/ai-lab/wallet/", name="ai-lab-wallet")

    @task(2)
    def progress_dashboard(self):
        if self.token:
            self._api("GET", "/api/v1/me/dashboard/", name="me-dashboard")

    @task(2)
    def quiz_round(self):
        if not self.token:
            return
        with self.client.post("/api/v1/quiz/start/", name="quiz-start",
                              json={"ingredient_slug": random.choice(self.drug_slugs)},
                              catch_response=True) as response:
            if response.status_code in (422, 429):
                # No question material for this drug, or the per-account
                # limits: expected content/capacity outcomes.
                response.success()
                return
            if response.status_code in (402, 403):
                # The account's plan does not include the quiz; a setup gap
                # that must stay visible instead of hiding the journey.
                response.failure(f"quiz plan gate {response.status_code}")
                return
            if response.status_code not in (200, 201):
                # The API answers 201 Created for a new quiz session.
                response.failure(f"quiz start {response.status_code}")
                return
            try:
                session = response.json()
            except ValueError:
                return
        session_id = session.get("id")
        questions = session.get("questions") or []
        if not session_id:
            return
        for question in questions[:10]:
            question_id = question.get("id") if isinstance(question, dict) else None
            if question_id is None:
                continue
            self._api("POST", f"/api/v1/quiz/{session_id}/answer/", name="quiz-answer",
                      json={"question_id": question_id, "selected_index": random.randint(0, 3)})
        self._api("POST", f"/api/v1/quiz/{session_id}/finish/", name="quiz-finish")

    @task(3)
    def drug_browse(self):
        if not self.token:
            return
        self._api("GET", "/api/v1/drugs/", name="drug-list")
        self._api("GET", f"/api/v1/drugs/{random.choice(self.drug_slugs)}/", name="drug-detail")

    @task(2)
    def lessons_and_calculators(self):
        if not self.token:
            return
        self._api("GET", "/api/v1/lessons/groups/", name="lesson-groups")
        self._api("GET", "/api/v1/lessons/chapters/J01/", name="lesson-chapter")
        self._api("GET", "/api/v1/calculators/", name="calculator-list")
        self._api("GET", f"/api/v1/calculators/{random.choice(self.calculators)}/", name="calculator-detail")

    @task(1)
    def supplements(self):
        if not self.token:
            return
        self._api("GET", "/api/v1/supplements/categories/", name="supplement-categories",
                  params={"store": "supplement"})
        self._api("GET", "/api/v1/supplements/monographs/", name="supplement-monographs",
                  params={"store": "supplement"})


class SiteUser(HttpUser):
    """An anonymous visitor on the public site."""

    host = SITE_HOST
    wait_time = between(1, 5)
    weight = 3

    def on_start(self):
        # See ApiUser.on_start: this is what keeps the site off the API host.
        if SITE_HOST:
            self.client.base_url = SITE_HOST.rstrip("/")
        # The public site publishes only some drugs, so fixed slugs would
        # answer 404. Take the ones the index actually links to.
        self.site_drugs = []
        response = self.client.get("/drugs/", name="site-drugs-index")
        if response.status_code == 200:
            self.site_drugs = list(dict.fromkeys(DRUG_LINK.findall(response.text)))[:50]

    @task(3)
    def home(self):
        self.client.get("/", name="site-home")

    @task(3)
    def drug_pages(self):
        self.client.get("/drugs/", name="site-drugs")
        if self.site_drugs:
            self.client.get(f"/drugs/{random.choice(self.site_drugs)}/", name="site-drug")

    @task(2)
    def blog_and_pages(self):
        self.client.get("/blog/", name="site-blog")
        self.client.get("/plans/", name="site-plans")
        self.client.get("/announcements/", name="site-announcements")

    @task(1)
    def site_search(self):
        self.client.get("/search/", name="site-search", params={"q": random.choice(QUESTIONS)[:60]})


class OtpUser(HttpUser):
    """Sign-up pressure without spending SMS credit."""

    host = API_HOST
    wait_time = between(2, 6)
    weight = 1

    def on_start(self):
        if API_HOST:
            self.client.base_url = API_HOST.rstrip("/")

    @task
    def request_code(self):
        with self.client.post("/api/v1/auth/otp/request/", name="auth-otp-request",
                              json={"phone": next_phone(), "purpose": "signup"},
                              catch_response=True) as response:
            if response.status_code in (200, 202):
                response.success()
            elif response.status_code == 409:
                # This number already finished sign-up: a real state, not a
                # server failure.
                response.success()
            elif response.status_code == 429:
                # Resend gap, per-number or per-address caps.
                response.success()
            else:
                response.failure(f"otp {response.status_code}")
