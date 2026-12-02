"""Application-scoped dependencies and explicit business-service wiring."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session, sessionmaker

from .dependencies import Dependencies
from .repository import ResourceRepository
from .storage import LocalStore, S3Store

if TYPE_CHECKING:
    from app.modules.administration.service import Service as AdministrationService
    from app.modules.auth.service import Service as AuthService
    from app.modules.diagnosis.service import Service as DiagnosisService
    from app.modules.interviews.service import Service as InterviewsService
    from app.modules.jobs.service import Service as JobsService
    from app.modules.matching.service import Service as MatchingService
    from app.modules.materials.service import Service as MaterialsService
    from app.modules.resumes.service import Service as ResumesService
    from app.modules.users.service import Service as UsersService

@dataclass
class Services:
    auth: AuthService = field(init=False)
    users: UsersService = field(init=False)
    resumes: ResumesService = field(init=False)
    diagnosis: DiagnosisService = field(init=False)
    materials: MaterialsService = field(init=False)
    jobs: JobsService = field(init=False)
    matching: MatchingService = field(init=False)
    interviews: InterviewsService = field(init=False)
    administration: AdministrationService = field(init=False)

@dataclass
class AppContext:
    sessions: sessionmaker[Session]
    storage: LocalStore | S3Store
    dependencies: Dependencies
    resources: ResourceRepository = field(init=False)
    services: Services = field(default_factory=Services)
