"""The four things a model does here. Each returns None (or the offline result) when it cannot be trusted."""
import base64
import json

from gapwatch.llm import guard, prompts
from gapwatch.llm.client import LLMUnavailable
from gapwatch.models import FrameReading
from gapwatch.reader import read_offline


class Jobs:
    def __init__(self, client, cache):
        self.client, self.cache = client, cache
        self.rejected = []      # what the guard refused, shown on the "How it works" page

    # 1. read a frame ------------------------------------------------------------------------
    def read(self, text, live=True):
        """Cheap first: the model is asked only when the offline reader met words it does not know."""
        offline = read_offline(text)
        if not offline.unknown:
            return offline
        saved = self.cache.get("read", text)
        if saved is not None:
            return FrameReading(**saved, source="llm-cache")
        if not live:
            return offline
        try:
            raw = self.client.ask([{"role": "system", "content": prompts.READ_FRAME}, {"role": "user", "content": f"Frame text: {text}"}],
                                  "read a frame", as_json=True)["content"]
        except LLMUnavailable:
            return offline
        got = guard.frame_reading(raw or "", text, offline)
        if got is None:
            self._reject("read a frame", raw)
            return offline
        self.cache.put("read", text, got.model_dump(exclude={"source"}))
        return got

    def read_saved_only(self, text):
        """For replaying recorded watches: uses saved model answers, never the network."""
        return self.read(text, live=False)

    # 2. describe a picture ------------------------------------------------------------------
    def picture(self, data, mime):
        """Picture -> plain text. The text then goes through exactly the same reader as every other frame."""
        url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        got = self.client.ask([{"role": "user", "content": [{"type": "text", "text": prompts.PICTURE},
                                                            {"type": "image_url", "image_url": {"url": url}}]}], "describe a picture", picture=True)
        return (got.get("content") or "").strip()[:300]

    # 3. answer a question -------------------------------------------------------------------
    def answer(self, question, tools, schema, watches, current, max_rounds=5):
        """Let the model call our lookup tools, then check its answer against what they returned."""
        messages = [{"role": "system", "content": prompts.ANSWER.format(watches=watches, current=current)}, {"role": "user", "content": question}]
        used = []
        try:
            for _ in range(max_rounds):
                got = self.client.ask(messages, "answer a question", tools=schema)
                calls = got.get("tool_calls") or []
                if not calls:
                    break
                messages.append({"role": "assistant", "content": got.get("content") or "", "tool_calls": calls})
                for c in calls[:4]:
                    name = c["function"]["name"]
                    try:
                        args = json.loads(c["function"].get("arguments") or "{}")
                        result = tools[name](**args)
                    except (KeyError, TypeError, ValueError) as e:
                        args, result = {}, {"error": f"bad call: {e}"}
                    used.append(dict(tool=name, args=args, result=result))
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(result)[:12_000]})
            else:
                return None
        except LLMUnavailable:
            return None
        text = (got.get("content") or "").strip()
        problem = guard.answer_problem(text, [u["result"] for u in used], question) if used else "answered without looking anything up"
        if problem:
            self._reject("answer a question", f"{text[:160]} ({problem})")
            return None
        return dict(answer=text, used=used)

    # 4. polish the summary ------------------------------------------------------------------
    def summary(self, facts):
        saved = self.cache.get("summary", facts)
        if saved:
            return saved
        try:
            got = (self.client.ask([{"role": "user", "content": prompts.SUMMARY.format(facts=facts)}], "polish the summary")["content"] or "").strip()
        except LLMUnavailable:
            return None
        problem = guard.summary_problem(got, facts)
        if problem:
            self._reject("polish the summary", f"{got[:160]} ({problem})")
            return None
        self.cache.put("summary", facts, got)
        return got

    def _reject(self, job, what):
        self.rejected = (self.rejected + [dict(job=job, what=str(what)[:300])])[-20:]
