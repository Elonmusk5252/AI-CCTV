import abc
import logging

from app.events.event import SecurityEvent

logger = logging.getLogger(__name__)


class CloudReporter(abc.ABC):
    """Future hook for the online service (dashboard, health, cloud backups).

    V1 ships only the NullCloudReporter so the seams exist without any cloud
    dependency. A real implementation can be added later without touching the
    pipeline or callers.
    """

    @abc.abstractmethod
    def report_event(self, event: SecurityEvent) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def heartbeat(self) -> None:
        raise NotImplementedError


class NullCloudReporter(CloudReporter):
    def report_event(self, event: SecurityEvent) -> None:
        pass

    def heartbeat(self) -> None:
        pass


def build_cloud_reporter(config) -> CloudReporter:
    if getattr(config, "cloud_enabled", False):
        logger.warning(
            "cloud.enabled is true but no online cloud reporter is implemented yet; using no-op"
        )
    return NullCloudReporter()
