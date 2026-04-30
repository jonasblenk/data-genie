from app.db.models import (
    ActionApproval,
    ApprovalStatus,
    AuditActorType,
    AuditEvent,
    AuditSeverity,
    ChatMessage,
    ChatRole,
    Connector,
    ConnectorStatus,
    DocumentStatus,
    Principal,
    PrincipalType,
    SourceDocument,
    SyncJob,
    SyncJobStatus,
    User,
    IdentityProvider,
)


def test_postgres_enums_persist_database_values() -> None:
    enum_columns = [
        (User.__table__.c.identity_provider.type, IdentityProvider),
        (Principal.__table__.c.principal_type.type, PrincipalType),
        (Principal.__table__.c.provider.type, IdentityProvider),
        (Connector.__table__.c.status.type, ConnectorStatus),
        (SyncJob.__table__.c.status.type, SyncJobStatus),
        (SourceDocument.__table__.c.status.type, DocumentStatus),
        (ChatMessage.__table__.c.role.type, ChatRole),
        (ActionApproval.__table__.c.status.type, ApprovalStatus),
        (AuditEvent.__table__.c.actor_type.type, AuditActorType),
        (AuditEvent.__table__.c.severity.type, AuditSeverity),
    ]

    for column_type, enum_cls in enum_columns:
        assert column_type.enums == [member.value for member in enum_cls]
