"""Pentest target safety (STRIDE: Elevation of privilege, SSRF).

A target must be registered, pass this URL check, and prove ownership with a
token file before any pentest runs against it. The pentest worker repeats the
check right before scanning to limit DNS rebinding.
"""

import ipaddress
import secrets
import socket
from urllib.parse import urlparse

VERIFY_PATH = "/.well-known/ush-verification.txt"


class UnsafeTargetError(ValueError):
    pass


def new_verification_token() -> str:
    return "ush-" + secrets.token_urlsafe(24)


def _addresses(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, None)})
    except socket.gaierror as exc:
        raise UnsafeTargetError(f"cannot resolve host {host!r}") from exc


Network = ipaddress.IPv4Network | ipaddress.IPv6Network
_PRIVATE_RANGES = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))
_METADATA_V6 = ipaddress.ip_address("fd00:ec2::254")


def _never_a_target(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Loopback, link local (instance metadata and ECS credentials live there), multicast, unspecified, reserved,
    and the IPv6 metadata address. No configuration can make these targets."""
    return (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved
            or ip == _METADATA_V6)


def _inside_private_range(network: Network) -> bool:
    return any(network.version == r.version and network.subnet_of(r) for r in _PRIVATE_RANGES)  # type: ignore[arg-type]


def parse_allowed_networks(text: str) -> tuple[Network, ...]:
    """Private networks a pentest may target (docs/DECISIONS.md D13), from a comma separated list of CIDRs.

    Meant for our own private subnets, where Juice Shop runs. Each network must sit inside an RFC 1918 or IPv6
    unique local range and must not hold the metadata address; anything else is refused, so a bad setting fails at
    startup instead of opening the scanner to other hosts.
    """
    networks = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        try:
            network = ipaddress.ip_network(part)
        except ValueError as exc:
            raise ValueError(f"{part!r} is not a network") from exc
        if not _inside_private_range(network):
            raise ValueError(f"{part} is not inside a private range")
        if _METADATA_V6 in network:
            raise ValueError(f"{part} contains the instance metadata address")
        networks.append(network)
    return tuple(networks)


def validate_target_url(url: str, allow_private: bool = False, allowed_networks: tuple[Network, ...] = ()) -> str:
    """Return a normalized base URL or raise UnsafeTargetError.

    Public addresses are accepted. Private ones only when inside allowed_networks (D13), and never the addresses in
    _never_a_target. allow_private skips the address check entirely and is for local development only.
    """
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https"):
        raise UnsafeTargetError("target must use http or https")
    if not p.hostname:
        raise UnsafeTargetError("target has no host")
    if p.username or p.password:
        raise UnsafeTargetError("credentials in the URL are not allowed")
    if not allow_private:
        for addr in _addresses(p.hostname):
            ip = ipaddress.ip_address(addr.split("%", 1)[0])
            if ip.is_global:
                continue
            if not _never_a_target(ip) and any(ip in network for network in allowed_networks):
                continue
            raise UnsafeTargetError(f"{p.hostname} resolves to a non public address")
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme}://{p.hostname}{port}{p.path.rstrip('/')}"


def verification_url(base_url: str) -> str:
    """The token file always lives at the host root, whatever the base path."""
    p = urlparse(base_url)
    return f"{p.scheme}://{p.netloc}{VERIFY_PATH}"
