"""What each agent must return. OpenAI structured outputs enforce these shapes."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Company(BaseModel):
    name: str
    ticker: str
    exchange: Optional[str]
    currency: Optional[str] = Field(description="ISO code of the trading currency, e.g. USD, INR")


class Task(BaseModel):
    role: str = Field(description="Short job title for this researcher, e.g. 'Data-centre demand analyst'")
    objective: str = Field(description="What to find out, in one or two sentences")


class Plan(BaseModel):
    in_scope: bool = Field(description="True if the request is about one to three listed stocks or ETFs")
    out_of_scope_reason: Optional[str]
    companies: list[Company]
    approach: str = Field(description="One sentence: how the team will answer this question")
    tasks: list[Task]


class Quote(BaseModel):
    price: Optional[float]
    currency: Optional[str]
    change_pct: Optional[float] = Field(description="Change on the day, in percent")
    as_of: Optional[str] = Field(description="Date of the quote, YYYY-MM-DD")
    week52_low: Optional[float]
    week52_high: Optional[float]
    market_cap: Optional[float] = Field(description="Full number in the trading currency, not abbreviated")
    pe_ttm: Optional[float]
    source_urls: list[str]


class Metric(BaseModel):
    label: str
    value: str = Field(description="Value with its unit, as the source states it, e.g. '45.2%' or '$3.1B'")
    period: Optional[str] = Field(description="Period or date it refers to")


class Finding(BaseModel):
    answer: str = Field(description="Direct answer to the objective in two to four sentences")
    key_points: list[str]
    metrics: list[Metric]
    not_found: list[str] = Field(description="Things the objective asked for that could not be found")
    source_urls: list[str]


class Review(BaseModel):
    enough: bool = Field(description="True if the research can answer the user's question")
    assessment: str = Field(description="One sentence on what is covered or missing")
    new_tasks: list[Task] = Field(description="Follow-up tasks that fill the gaps; empty if enough")


class Verdict(BaseModel):
    ticker: str
    recommendation: Literal["BUY", "HOLD", "SELL", "INSUFFICIENT_DATA"]
    confidence: Literal["LOW", "MEDIUM", "HIGH"]
    rationale: str


class Report(BaseModel):
    headline: str = Field(description="The answer to the user's question in one sentence")
    verdicts: list[Verdict] = Field(description="One per company")
    bull_case: list[str]
    bear_case: list[str]
    report_markdown: str = Field(description="The brief, using ## headings and [n] source citations")
