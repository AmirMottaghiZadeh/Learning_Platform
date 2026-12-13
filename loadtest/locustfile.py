"""Simulated user journeys for the Pharmenta API and public site.

Every journey is a real HTTP request against the deployed services. Paid
provider calls and SMS are replaced by the backend's load-test mode, which
applies only to accounts whose username starts with LOADTEST_USER_PREFIX and
phones that start with LOADTEST_PHONE_PREFIX.

Environment:
  LOCUST_HOST          API base URL (also the default for the site)
  SITE_HOST            public site base URL (defaults to LOCUST_HOST)
  LOCUST_ACCOUNTS      JSON list [{"username","password"}, ...]
  LOCUST_ACCOUNTS_FILE path to the same JSON when inline is too long
  LOADTEST_ASK_TIMEOUT seconds to wait for one smart-search job (default 90)
"""

import json
import os
import random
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
PHONES = json.loads(os.environ.get("LOADTEST_PHONES", '["09000000001","09000000002","09000000003"]'))


class ApiUser(HttpUser):
    """A signed-in app user: smart search, wallet, quiz, progress, content."""

    host = API_HOST
    wait_time = between(1, 4)
    weight = 6

    def on_start(self):
        self.token = ""
        self.drug_slugs = list(FALLBACK_DRUGS)
        self.calculators = list(FALLBACK_CALCULATORS)
        if not ACCOUNTS:
            return
        account = random.choice(ACCOUNTS)
        with self.client.post("/api/v1/auth/login/", name="auth-login",
                              json={"username": account["username"], "password": account["password"],
                                    "device_name": "locust"},
                              catch_response=True) as response:
            if response.status_code == 200:
                self.token = response.json().get("access_token", "")
                self.client.headers.update({"Authorization": f"Bearer {self.token}"})
            elif response.status_code in (400, 401, 403, 429):
                response.success()
            else:
                response.failure(f"login {response.status_code}")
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

    def _get_json(self, path, name):
        try:
            response = self.client.get(path, name=name)
            return response.json() if response.status_code == 200 else {}
        except ValueError:
            return {}

    @task(4)
    def smart_search(self):
        if not self.token:
            return
        question = random.choice(QUESTIONS)
        payload = {"question": question, "model": "luna", "sources": ["uptodate"],
                   "request_id": f"locust-{uuid.uuid4().hex}"}
        with self.client.post("/api/v1/ai-lab/ask/", name="ai-lab-ask", json=payload,
                              catch_response=True) as response:
            if response.status_code == 429:
                # One active job per account and the hourly cap are expected
                # outcomes under load, not defects.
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
            response = self.client.get(f"/api/v1/ai-lab/results/{job_id}/", name="ai-lab-result")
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
            self.client.get("/api/v1/ai-lab/wallet/", name="ai-lab-wallet")

    @task(2)
    def progress_dashboard(self):
        if self.token:
            self.client.get("/api/v1/me/dashboard/", name="me-dashboard")

    @task(2)
    def quiz_round(self):
        if not self.token:
            return
        with self.client.post("/api/v1/quiz/start/", name="quiz-start",
                              json={"ingredient_slug": random.choice(self.drug_slugs)},
                              catch_response=True) as response:
            if response.status_code in (422, 403, 429):
                response.success()
                return
            if response.status_code != 200:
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
            self.client.post(f"/api/v1/quiz/{session_id}/answer/", name="quiz-answer",
                             json={"question_id": question_id, "selected_index": random.randint(0, 3)})
        self.client.post(f"/api/v1/quiz/{session_id}/finish/", name="quiz-finish")

    @task(3)
    def drug_browse(self):
        slug = random.choice(self.drug_slugs)
        self.client.get("/api/v1/drugs/", name="drug-list")
        self.client.get(f"/api/v1/drugs/{slug}/", name="drug-detail")

    @task(2)
    def lessons_and_calculators(self):
        self.client.get("/api/v1/lessons/groups/", name="lesson-groups")
        self.client.get("/api/v1/lessons/chapters/J01/", name="lesson-chapter")
        self.client.get("/api/v1/calculators/", name="calculator-list")
        self.client.get(f"/api/v1/calculators/{random.choice(self.calculators)}/", name="calculator-detail")

    @task(1)
    def supplements(self):
        self.client.get("/api/v1/supplements/categories/", name="supplement-categories")
        self.client.get("/api/v1/supplements/monographs/", name="supplement-monographs")


class SiteUser(HttpUser):
    """An anonymous visitor on the public site."""

    host = SITE_HOST
    wait_time = between(1, 5)
    weight = 3

    @task(3)
    def home(self):
        self.client.get("/", name="site-home")

    @task(3)
    def drug_pages(self):
        self.client.get("/drugs/", name="site-drugs")
        self.client.get(f"/drugs/{random.choice(FALLBACK_DRUGS)}/", name="site-drug")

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

    @task
    def request_code(self):
        with self.client.post("/api/v1/auth/otp/request/", name="auth-otp-request",
                              json={"phone": random.choice(PHONES)}, catch_response=True) as response:
            if response.status_code in (200, 202, 429):
                response.success()
            else:
                response.failure(f"otp {response.status_code}")
