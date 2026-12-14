from sqlalchemy import text
from sqlalchemy.orm import Session

from app.branding import get_branding
from app.config import Settings
from app.errors import InvalidInputError
from app.models import Setting
from app.schemas.admin import InstanceSettings, InstanceSettingsUpdate, InstanceStatus
from app.schemas.public import PublicConfig
from app.services import accounts, captcha, history, limits, storage
from app.version import VERSION

_REGISTRATION = "registration_enabled"


def check_database(db: Session) -> None:
    db.execute(text("SELECT 1"))


def registration_enabled(db: Session) -> bool:
    row = db.get(Setting, _REGISTRATION)
    return row is not None and row.value == "true"


def public_config(settings: Settings, db: Session) -> PublicConfig:
    return PublicConfig(
        app_name=get_branding().name,
        version=VERSION,
        setup_required=accounts.user_count(db) == 0,
        registration_open=registration_enabled(db),
        password_login_enabled=settings.password_login_enabled,
        oidc_enabled=settings.oidc_enabled,
        oidc_provider_name=settings.oidc_provider_name,
        trash_retention_days=limits.trash_retention_days(db),
        max_image_mb=limits.max_image_mb(db),
        history_enabled=limits.history(db)[0] != "off",
        captcha=captcha.public(db),
    )


def get_settings(db: Session) -> InstanceSettings:
    history_mode, history_limit = limits.history(db)
    return InstanceSettings(
        registration_enabled=registration_enabled(db),
        default_storage_limit_bytes=storage.default_limit(db),
        trash_retention_days=limits.trash_retention_days(db),
        max_image_mb=limits.max_image_mb(db),
        session_days=limits.session_days(db),
        history_mode=history_mode,
        history_limit=history_limit,
    )


def update_settings(db: Session, update: InstanceSettingsUpdate) -> InstanceSettings:
    if update.registration_enabled is not None:
        db.merge(Setting(key=_REGISTRATION, value="true" if update.registration_enabled else "false"))
    if "default_storage_limit_bytes" in update.model_fields_set:
        storage.set_default_limit(db, update.default_storage_limit_bytes)
    for key in (limits.TRASH_RETENTION_DAYS, limits.MAX_IMAGE_MB, limits.SESSION_DAYS):
        value = getattr(update, key)
        if value is not None:
            limits.set_value(db, key, value)
    if update.history_mode is not None or update.history_limit is not None:
        mode, limit = limits.history(db)
        mode = update.history_mode or mode
        limit = update.history_limit or limit
        if mode == "versions" and limit > limits.MAX_HISTORY_VERSIONS:
            raise InvalidInputError(
                "history_limit_too_high", f"Keep at most {limits.MAX_HISTORY_VERSIONS} versions of a note"
            )
        limits.set_history(db, mode, limit)
        # Versions beyond a lower limit go at once, as the administration warns.
        history.prune_all(db)
    db.commit()
    return get_settings(db)


def status(settings: Settings, db: Session) -> InstanceStatus:
    return InstanceStatus(
        version=VERSION,
        oidc_enabled=settings.oidc_enabled,
        password_login_enabled=settings.password_login_enabled,
        user_count=accounts.user_count(db),
    )
