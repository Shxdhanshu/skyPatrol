"""The structured record every reader (offline, LLM, vision) must return."""
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["person", "vehicle", "animal", "fire", "gate", "object", "unclear"]
Activity = Literal["standing", "loitering", "walking", "running", "crouching", "lying", "cutting",
                   "climbing", "forcing", "working", "driving", "parked", "open"]
Role = Literal["guard", "staff", "courier"]


DOING = {"forcing": "forcing a way in", "lying": "lying on the ground", "climbing": "climbing over", "cutting": "cutting through", "open": ""}


class Reading(BaseModel):
    """One thing seen in one frame."""
    kind: Kind
    label: str = Field("", max_length=40)            # "truck", "dog", "tarp"
    colour: str | None = Field(None, max_length=20)  # vehicle colour, or clothing colour for people
    make: str | None = Field(None, max_length=30)
    clothing: str | None = Field(None, max_length=30)
    role: Role | None = None
    activity: Activity | None = None
    tools: list[str] = Field(default_factory=list, max_length=5)
    vague: bool = False                              # seen, but not well enough to be sure
    quote: str = Field("", max_length=300)           # words in the frame text this came from

    def describe(self):
        if self.kind == "unclear":
            return "something unclear"
        if self.kind == "person":
            who = {"guard": "guard", "staff": "staff member", "courier": "courier"}.get(self.role, "person")
            if self.clothing:
                who += f" in {self.colour + ' ' if self.colour else ''}{self.clothing}"
            doing = DOING.get(self.activity, self.activity or "")
            tools = f" with {', '.join(self.tools)}" if self.tools else ""
            return f"{who}{' ' + doing if doing else ''}{tools}"
        if self.kind == "vehicle":
            name = " ".join(w for w in (self.colour, self.make, self.label or "vehicle") if w)
            doing = "unloading" if self.activity == "working" else self.activity
            return f"{name}{' ' + doing if doing else ''}"
        if self.kind == "gate":
            return "gate open"
        return self.label or self.kind


class FrameReading(BaseModel):
    readings: list[Reading] = Field(default_factory=list, max_length=8)
    source: Literal["offline", "llm", "llm-cache"] = "offline"
    unknown: list[str] = Field(default_factory=list)  # words the offline reader did not know
