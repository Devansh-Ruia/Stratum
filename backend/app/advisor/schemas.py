from pydantic import BaseModel


class AdvisorResponse(BaseModel):
    advisor_response: str
