from typing import Optional

from sqlmodel import Field, SQLModel


class Requirement(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True, nullable=False)
    title: str
    description: Optional[str] = None


class TestCase(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True, nullable=False)
    title: str
    description: Optional[str] = None


class TraceLink(SQLModel, table=True):
    requirement_id: int = Field(foreign_key="requirement.id", primary_key=True)
    test_case_id: int = Field(foreign_key="testcase.id", primary_key=True)
