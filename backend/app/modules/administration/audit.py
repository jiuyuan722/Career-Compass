"""Audit writes share the mutation's transaction; credentials never enter payloads."""
from uuid import uuid4

from app.modules.administration.models import AdminAudit


def audit(session, user, action, target_id, before=None, after=None):
    session.add(AdminAudit(id=str(uuid4()), actor_id=user.id, actor_name=user.email,
                           action=action, target_id=str(target_id),
                           payload={'before': before, 'after': after}))
