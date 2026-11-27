"""Response collectors for different API backends."""

from qa.collectors.mock_collector import collect_with_mock_api
from qa.collectors.pwa_collector import collect_with_pwa_api
from qa.collectors.chat_api_collector import collect_with_chat_api

__all__ = ["collect_with_mock_api", "collect_with_pwa_api", "collect_with_chat_api"]
