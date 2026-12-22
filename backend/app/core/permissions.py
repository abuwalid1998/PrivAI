"""Roles (RBAC) and the attribute checks layered on top (ABAC)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

ROLES: dict[str, set[str]] = {
    # Runs the platform. Deliberately cannot see data, restore identities or approve.
    "ADMIN": {"admin", "sources.manage", "dashboard.read", "policy.read", "audit.read"},
    # Writes rules. Publishing needs someone with policy.approve.
    "POLICY_MANAGER": {"policy.read", "policy.write", "task.create", "task.read", "dashboard.read"},
    "ANALYST": {"task.create", "task.read", "ai.execute", "detokenize", "policy.read", "dashboard.read"},
    # Privacy / compliance officer.
    "REVIEWER": {"approve", "policy.approve", "policy.read", "task.read", "dashboard.read", "audit.read"},
    "AUDITOR": {"audit.read", "dashboard.read", "policy.read"},
    # API keys for AI agents. No path to an original value.
    "AGENT": {"task.create", "task.read", "ai.execute", "policy.read", "detokenize.request"},
}
ASSIGNABLE = [r for r in ROLES if r != "AGENT"]


@dataclass
class Principal:
    id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_code: str
    label: str
    kind: str = "user"  # user | agent
    department: str = ""
    roles: set[str] = field(default_factory=set)

    @property
    def permissions(self) -> set[str]:
        return set().union(*(ROLES.get(r, set()) for r in self.roles)) if self.roles else set()

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def sees_department(self, department: str) -> bool:
        """Reviewers and auditors work across departments; everyone else stays in theirs."""
        return department == self.department or bool({"REVIEWER", "AUDITOR"} & self.roles)
