"""One request to a language model. Gemini and Groq both speak the OpenAI chat format, so one function serves both."""
import json
import os
import time

import httpx

PROVIDERS = {   # price in dollars per million tokens (input, output), read from the providers' pages on 2026-12-22
    "gemini": dict(url="https://generativelanguage.googleapis.com/v1beta/openai", key="GEMINI_API_KEY", model="gemini-3.5-flash-lite",
                   price=(0.30, 2.50), sees_pictures=True),
    "groq": dict(url="https://api.groq.com/openai/v1", key="GROQ_API_KEY", model="openai/gpt-oss-120b", price=(0.33, 0.71), sees_pictures=False),
}
TRY_AGAIN = {429, 500, 502, 503, 504}


class LLMUnavailable(Exception):
    """No model could answer. The caller must use its offline version."""


class Client:
    def __init__(self, env=None, transport=None, pause=0.6):
        self.env = os.environ if env is None else env
        self.http = httpx.Client(timeout=float(self.env.get("LLM_TIMEOUT_S", 12)), transport=transport)
        self.pause = pause
        self.daily_cap = int(self.env.get("LLM_DAILY_CAP", 400))
        self.resting = {}       # provider -> time until which it is skipped after failing
        self.day, self.today = None, 0
        self.log = []           # last calls: provider, job, ms, tokens, dollars, error

    def ready(self, picture=False):
        order = [p.strip() for p in self.env.get("LLM_ORDER", "gemini,groq").split(",")]
        return [p for p in order if p in PROVIDERS and self.env.get(PROVIDERS[p]["key"])
                and (PROVIDERS[p]["sees_pictures"] or not picture)]

    def status(self):
        names = self.ready()
        return dict(on=bool(names), providers=names, calls_today=self.today, daily_cap=self.daily_cap, recent=self.log[-12:])

    def ask(self, messages, job, tools=None, as_json=False, picture=False):
        """Try each provider in order, twice each. Returns the assistant message as a dict."""
        providers = self.ready(picture)
        if not providers:
            raise LLMUnavailable("no API key is set")
        today = time.strftime("%Y-%m-%d")
        if self.day != today:
            self.day, self.today = today, 0
        if self.today >= self.daily_cap:
            raise LLMUnavailable("today's call limit is used up")
        problem = "all providers are resting after errors"
        for name in providers:
            if self.resting.get(name, 0) > time.time():
                continue
            p = PROVIDERS[name]
            body = dict(model=self.env.get(f"{name.upper()}_MODEL") or p["model"], messages=messages, temperature=0)
            if tools:
                body["tools"] = tools
            if as_json:
                body["response_format"] = {"type": "json_object"}
            for attempt in range(2):
                began = time.time()
                self.today += 1
                try:
                    r = self.http.post(p["url"] + "/chat/completions", json=body, headers={"Authorization": f"Bearer {self.env[p['key']]}"})
                    if r.status_code == 200:
                        data = r.json()
                        message = data["choices"][0]["message"]
                        use = data.get("usage") or {}
                        tokens = (use.get("prompt_tokens", 0), use.get("completion_tokens", 0))
                        self._note(name, job, began, tokens, p["price"])
                        return message
                    problem = f"{name} answered {r.status_code}"
                    again = r.status_code in TRY_AGAIN
                except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError, TypeError) as e:
                    problem, again = f"{name}: {type(e).__name__}", True
                self._note(name, job, began, (0, 0), p["price"], problem)
                if not again:
                    break
                time.sleep(self.pause * (attempt + 1))
            self.resting[name] = time.time() + 60
        raise LLMUnavailable(problem)

    def _note(self, provider, job, began, tokens, price, error=None):
        self.log = (self.log + [dict(provider=provider, job=job, ms=round(1000 * (time.time() - began)), tokens=sum(tokens),
                                     dollars=round((tokens[0] * price[0] + tokens[1] * price[1]) / 1e6, 6), error=error)])[-50:]
