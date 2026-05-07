from pydantic import BaseModel


class RequirementCreate(BaseModel):
    key: str
    title: str
    description: str | None = None


class TestCaseCreate(BaseModel):
    key: str
    title: str
    description: str | None = None


class TraceLinkCreate(BaseModel):
    requirement_key: str
    test_case_key: str
