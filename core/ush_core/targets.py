"""Pentest target safety (STRIDE: Elevation of privilege, SSRF).

A target must be registered, pass this URL check, and prove ownership with a
token file before any pentest runs against it. The pentest worker repeats the
check right before scanning to limit DNS rebinding.
"""

import ipaddress
import re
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


# IPv6 ranges that carry an IPv4 address inside (NAT64, IPv4 compatible, 6to4, Teredo). Python can call them global
# even when the IPv4 inside is metadata or private, so they are never targets.
_EMBEDS_IPV4 = tuple(ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "::/96", "2002::/16",
                                                       "2001::/32"))
# A label like 012 or 0x0a: hosts made only of these are IPv4 in a form parsers disagree on.
_NUMERIC_LABEL = re.compile(r"0x[0-9a-f]*|[0-9]+", re.IGNORECASE)

IP = ipaddress.IPv4Address | ipaddress.IPv6Address


def _never_a_target(ip: IP) -> bool:
    """Loopback, link local (instance metadata and ECS credentials live there), multicast, unspecified, reserved,
    the IPv6 metadata address, and IPv6 forms that wrap an IPv4 address. No configuration can make these targets."""
    return (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved
            or ip == _METADATA_V6 or (ip.version == 6 and any(ip in n for n in _EMBEDS_IPV4)))


def _as_ip_literal(host: str) -> IP | None:
    """The host as an IP address, None for a name. Refuses numeric hosts that are not plain dotted decimal, since
    the scanner might read 012.024.012.005 as a different address than our check did."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    if all(_NUMERIC_LABEL.fullmatch(label) for label in host.split(".")):
        raise UnsafeTargetError(f"{host} is a numeric host in an ambiguous form; write the address in dotted decimal")
    return None


def _judged(ip: IP) -> IP:
    """An IPv4 mapped IPv6 address is judged as the IPv4 address it wraps."""
    return ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip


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
    literal = _as_ip_literal(p.hostname)
    if not allow_private:
        for addr in _addresses(p.hostname):
            ip = _judged(ipaddress.ip_address(addr.split("%", 1)[0]))
            if _never_a_target(ip):
                raise UnsafeTargetError(f"{p.hostname} resolves to an address that is never a target")
            if ip.is_global:
                continue
            if any(ip in network for network in allowed_networks):
                if literal is None:
                    # A name could be re-resolved by the scanner to somewhere else (DNS rebinding); a literal cannot.
                    raise UnsafeTargetError("a private target must be given as an IP address, not a host name")
                continue
            raise UnsafeTargetError(f"{p.hostname} resolves to a non public address")
    # Return the address in canonical form so every later reader parses the same thing we checked.
    host = p.hostname if literal is None else (f"[{literal}]" if literal.version == 6 else str(literal))
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme}://{host}{port}{p.path.rstrip('/')}"


def verification_url(base_url: str) -> str:
    """The token file always lives at the host root, whatever the base path."""
    p = urlparse(base_url)
    return f"{p.scheme}://{p.netloc}{VERIFY_PATH}"
