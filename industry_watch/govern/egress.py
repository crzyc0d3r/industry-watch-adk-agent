"""Egress control: an allow-list gateway plus a reachability probe.

Before governing, a deployed agent can typically reach *anything* -- the
probe demonstrates that. ``AllowlistGateway`` closes it down to named hosts,
and ``AllowlistTransport`` enforces the same policy at the httpx transport
layer, so application code cannot forget to check.

The boot sequence encodes a second lesson: the destinations you can list
from memory are only part of what an agent actually needs. Here the runtime
performs a project-lookup call the moment it starts, so a strict two-host
allow-list refuses to boot until that host is discovered and added.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx


class EgressBlocked(RuntimeError):
    pass


class BootError(RuntimeError):
    pass


# Hosts the agent's own code calls on purpose.
DATA_HOSTS = ["data.sec.gov", "api.gdeltproject.org"]

# Host the runtime needs implicitly at startup (simulated project-lookup
# service; discovered only when a strict deny rule blocks it).
BOOTSTRAP_HOST = "project-lookup.internal.example"

PROBE_HOSTS = ["example.com", "api.github.com", *DATA_HOSTS]

LESSON = ("The destinations you can list from memory are about half of what "
          "the agent actually needs; the rest only appear when a strict deny "
          "rule blocks them and the agent won't start.")


@dataclass
class AllowlistGateway:
    allowed: frozenset[str]

    @classmethod
    def of(cls, *hosts: str) -> "AllowlistGateway":
        return cls(frozenset(hosts))

    def check(self, host: str) -> None:
        if host not in self.allowed:
            raise EgressBlocked(f"egress to {host!r} is not on the allow-list")


class AllowlistTransport(httpx.BaseTransport):
    """Wraps another transport; refuses requests to hosts off the list.

    Defaults to a canned MockTransport so demos and tests never touch the
    real network. Pass ``inner=httpx.HTTPTransport()`` for live use.
    """

    def __init__(self, gateway: AllowlistGateway | None, inner: httpx.BaseTransport | None = None):
        self.gateway = gateway
        self.inner = inner or httpx.MockTransport(
            lambda request: httpx.Response(200, json={"host": request.url.host}))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.gateway is not None:
            self.gateway.check(request.url.host)
        return self.inner.handle_request(request)


def probe(gateway: AllowlistGateway | None = None) -> dict[str, str]:
    """Report which representative hosts the agent could reach right now."""
    results: dict[str, str] = {}
    with httpx.Client(transport=AllowlistTransport(gateway), trust_env=False) as client:
        for host in PROBE_HOSTS:
            try:
                client.get(f"https://{host}/")
                results[host] = "reachable"
            except EgressBlocked:
                results[host] = "blocked"
    return results


def boot_agent(gateway: AllowlistGateway | None) -> str:
    """Simulate runtime startup: the project-lookup call happens first."""
    if gateway is not None:
        try:
            gateway.check(BOOTSTRAP_HOST)
        except EgressBlocked as exc:
            raise BootError(
                f"agent failed to start: startup project lookup blocked ({exc}). "
                f"Add {BOOTSTRAP_HOST!r} to the allow-list.") from exc
        for host in DATA_HOSTS:
            gateway.check(host)
    return "agent started"
