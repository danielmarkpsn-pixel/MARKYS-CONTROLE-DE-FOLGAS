"""Additional operational records, isolated by access unit."""
from datetime import date
from sqlalchemy import Date, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

class VacationPeriod(Base):
    __tablename__ = "vacation_periods"
    __table_args__ = (
        ForeignKeyConstraint(["employee_id", "access_unit_id"], ["employees.id", "employees.access_unit_id"]),
        UniqueConstraint("access_unit_id", "employee_id", "start_year"),
        UniqueConstraint("id", "access_unit_id", "employee_id"),
        CheckConstraint("entitlement_days BETWEEN 1 AND 30"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    access_unit_id: Mapped[int] = mapped_column(ForeignKey("access_units.id"), index=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    start_year: Mapped[int] = mapped_column(Integer)
    entitlement_days: Mapped[int] = mapped_column(Integer, default=30)

class VacationRequest(Base):
    __tablename__ = "vacation_requests"
    __table_args__ = (
        ForeignKeyConstraint(["employee_id", "access_unit_id"], ["employees.id", "employees.access_unit_id"]),
        UniqueConstraint("id", "access_unit_id", "employee_id"),
        CheckConstraint("requested_days BETWEEN 1 AND 30"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    access_unit_id: Mapped[int] = mapped_column(ForeignKey("access_units.id"), index=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    planned_start: Mapped[date] = mapped_column(Date)
    requested_days: Mapped[int] = mapped_column(Integer)
    actual_start: Mapped[date | None] = mapped_column(Date, nullable=True)

class VacationAllocation(Base):
    __tablename__ = "vacation_allocations"
    __table_args__ = (
        ForeignKeyConstraint(["request_id", "access_unit_id", "employee_id"], ["vacation_requests.id", "vacation_requests.access_unit_id", "vacation_requests.employee_id"]),
        ForeignKeyConstraint(["period_id", "access_unit_id", "employee_id"], ["vacation_periods.id", "vacation_periods.access_unit_id", "vacation_periods.employee_id"]),
        UniqueConstraint("request_id", "period_id"),
        CheckConstraint("days BETWEEN 1 AND 30"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    access_unit_id: Mapped[int] = mapped_column(Integer, index=True)
    employee_id: Mapped[int] = mapped_column(Integer)
    request_id: Mapped[int] = mapped_column(Integer)
    period_id: Mapped[int] = mapped_column(Integer)
    days: Mapped[int] = mapped_column(Integer)

class License(Base):
    __tablename__ = "employee_licenses"
    __table_args__ = (
        ForeignKeyConstraint(["employee_id", "access_unit_id"], ["employees.id", "employees.access_unit_id"]),
        CheckConstraint("days > 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    access_unit_id: Mapped[int] = mapped_column(ForeignKey("access_units.id"), index=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    certificate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    start_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(100))
    days: Mapped[int] = mapped_column(Integer)

class CalendarNotice(Base):
    __tablename__ = "calendar_notices"
    id: Mapped[int] = mapped_column(primary_key=True)
    access_unit_id: Mapped[int] = mapped_column(ForeignKey("access_units.id"), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="LEMBRETE")
