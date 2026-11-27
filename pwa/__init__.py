"""PWA (cookie-authenticated web app) client - cookie auth, vault upload, scoped chat."""

from pwa.auth import ensure_authenticated, login_with_credentials
from pwa.bootstrap import bootstrap_qa_session
from pwa.client import PWAClient
from pwa.config import PWAConfig, load_pwa_config

__all__ = [
    "PWAConfig",
    "PWAClient",
    "bootstrap_qa_session",
    "ensure_authenticated",
    "load_pwa_config",
    "login_with_credentials",
]
