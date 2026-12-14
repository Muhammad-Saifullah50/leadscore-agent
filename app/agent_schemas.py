"""Private structured outputs used inside the qualification agent loop."""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import BuyingIntent, CompanyFit, Seniority


class AgentAssessment(BaseModel):
    """Semantic labels and an optional source-grounded homepage paraphrase."""

    model_config = ConfigDict(extra="forbid")

    seniority: Seniority | None = None
    company_fit: CompanyFit | None = None
    buying_intent: BuyingIntent | None = None
    company_summary: str | None = Field(default=None, max_length=500)
