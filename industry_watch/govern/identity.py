"""Scoped identity: least-privilege roles and a usage-based audit.

The default runtime identity is broad -- it can administer storage the agent
never touches. The scoped identity carries exactly four narrow permissions:
make model calls, write logs, write traces, and count against quota.

``least_privilege_report`` compares what an identity GRANTS with what a run
actually USED. Dropping a permission and losing nothing is the proof that
the agent never needed it.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ServiceIdentity:
    name: str
    roles: frozenset[str]

    def permissions(self) -> frozenset[str]:
        perms: set[str] = set()
        for role in self.roles:
            perms |= ROLE_PERMISSIONS.get(role, set())
        return frozenset(perms)


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "aiplatform.user": {"model.generate"},
    "logging.logWriter": {"logging.write"},
    "cloudtrace.agent": {"trace.append"},
    "serviceusage.serviceUsageConsumer": {"quota.consume"},
    "storage.objectAdmin": {"storage.read", "storage.write", "storage.delete"},
    "artifactregistry.writer": {"artifact.push"},
    "project.editor": {"project.configure", "iam.modify"},
}

DEFAULT_RUNTIME_IDENTITY = ServiceIdentity(
    "shared-runtime-default",
    frozenset({
        "aiplatform.user", "logging.logWriter", "cloudtrace.agent",
        "serviceusage.serviceUsageConsumer",
        # broad grants the agent never uses:
        "storage.objectAdmin", "artifactregistry.writer", "project.editor",
    }),
)

SCOPED_IDENTITY = ServiceIdentity(
    "industry-watch-agent",
    frozenset({
        "aiplatform.user",                      # make model calls
        "logging.logWriter",                    # write logs
        "cloudtrace.agent",                     # write traces
        "serviceusage.serviceUsageConsumer",    # count against the right quota
    }),
)


@dataclass
class PermissionRecorder:
    """Collects the permissions a run actually exercises."""

    used: set[str] = field(default_factory=set)

    def record(self, permission: str) -> None:
        self.used.add(permission)


def least_privilege_report(identity: ServiceIdentity, used: set[str]) -> dict:
    granted = identity.permissions()
    return {
        "identity": identity.name,
        "granted": sorted(granted),
        "used": sorted(used),
        "missing": sorted(set(used) - set(granted)),   # would break at runtime
        "unused": sorted(set(granted) - set(used)),    # candidates to drop
    }
