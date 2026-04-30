from fastapi import APIRouter

from app.api.routes.approvals import router as approvals_router
from app.api.routes.admin_documents import router as admin_documents_router
from app.api.routes.admin_settings import router as admin_settings_router
from app.api.routes.admin_users import router as admin_users_router
from app.api.routes.chat import router as chat_router
from app.api.routes.auth import router as auth_router
from app.api.routes.bootstrap import router as bootstrap_router
from app.api.routes.connectors import router as connectors_router
from app.api.routes.health import router as health_router
from app.api.routes.retrieval import router as retrieval_router
from app.api.routes.user_settings import router as user_settings_router

api_router = APIRouter()
api_router.include_router(approvals_router, prefix="/approvals", tags=["approvals"])
api_router.include_router(admin_documents_router, prefix="/admin/documents", tags=["admin-documents"])
api_router.include_router(admin_settings_router, prefix="/admin/settings", tags=["admin-settings"])
api_router.include_router(admin_users_router, prefix="/admin/users", tags=["admin-users"])
api_router.include_router(auth_router, prefix="/auth", tags=["auth"])
api_router.include_router(bootstrap_router, prefix="/bootstrap", tags=["bootstrap"])
api_router.include_router(chat_router, prefix="/chat", tags=["chat"])
api_router.include_router(connectors_router, prefix="/connectors", tags=["connectors"])
api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(retrieval_router, prefix="/retrieval", tags=["retrieval"])
api_router.include_router(user_settings_router, prefix="/user-settings", tags=["user-settings"])
