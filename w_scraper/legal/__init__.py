"""Legal compliance helpers: robots.txt handling, consent logging, and policy enforcement."""

from .policy import AccessDecision, AccessPolicy, AccessRequest
from .robots import RobotsCache, RobotsFetcher
from .consent import ConsentRecord, ConsentRegistry

__all__ = [
    "AccessDecision",
    "AccessPolicy",
    "AccessRequest",
    "RobotsCache",
    "RobotsFetcher",
    "ConsentRecord",
    "ConsentRegistry",
]
