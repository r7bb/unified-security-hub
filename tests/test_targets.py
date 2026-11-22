"""Threat test: unauthorized or internal pentest targets (docs/THREAT_MODEL.md T6)."""

import ipaddress

import pytest

from ush_core.targets import (
    UnsafeTargetError,
    parse_allowed_networks,
    validate_target_url,
    verification_url,
)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:3000",
    "http://169.254.169.254/latest/meta-data",
    "http://10.0.0.5",
    "http://[::1]/",
    "ftp://93.184.216.34",
    "http://user:pass@93.184.216.34",
])
def test_unsafe_targets_rejected(url):
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url)


def test_public_ip_accepted():
    assert validate_target_url("http://93.184.216.34:3000/api/") == "http://93.184.216.34:3000/api"


def test_private_allowed_only_when_explicit():
    assert validate_target_url("http://127.0.0.1:3000", allow_private=True) == "http://127.0.0.1:3000"


def test_token_file_at_host_root():
    assert verification_url("http://93.184.216.34:3000/api") == \
        "http://93.184.216.34:3000/.well-known/ush-verification.txt"


# D13: our own private Juice Shop, and nothing else private.
JUICE_SHOP_SUBNETS = "10.20.10.0/24,10.20.11.0/24"


def test_a_target_in_an_allowed_private_network_is_accepted():
    allowed = parse_allowed_networks(JUICE_SHOP_SUBNETS)
    assert validate_target_url("http://10.20.10.5:3000", allowed_networks=allowed) == "http://10.20.10.5:3000"


@pytest.mark.parametrize("url", [
    "http://10.20.0.5",        # our public subnet (ALB, API): not in the allowlist
    "http://10.0.0.5",         # private, someone else's network
    "http://192.168.1.1",
])
def test_private_targets_outside_the_allowlist_are_still_rejected(url):
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url, allowed_networks=parse_allowed_networks(JUICE_SHOP_SUBNETS))


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest/meta-data",   # instance metadata
    "http://169.254.170.2/v2/credentials",       # ECS task credentials
    "http://127.0.0.1:3000",
    "http://[fd00:ec2::254]/",                    # IPv6 instance metadata
])
def test_metadata_and_loopback_stay_blocked_whatever_the_allowlist(url):
    # Even a hand built allowlist that skips parse_allowed_networks cannot open these.
    wide = (ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("127.0.0.0/8"),
            ipaddress.ip_network("fd00::/8"))
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url, allowed_networks=wide)


@pytest.mark.parametrize("text", [
    "0.0.0.0/0",            # everything
    "8.8.8.0/24",           # public
    "169.254.0.0/16",       # link local, includes metadata
    "127.0.0.0/8",          # loopback
    "fd00:ec2::/64",        # private IPv6, but holds the metadata address
    "10.0.0.0/7",           # wider than any private range
    "not a network",
])
def test_an_unsafe_allowlist_is_refused_at_startup(text):
    with pytest.raises(ValueError):
        parse_allowed_networks(text)


def test_an_empty_allowlist_allows_nothing_private():
    assert parse_allowed_networks("") == ()
    with pytest.raises(UnsafeTargetError):
        validate_target_url("http://10.20.10.5:3000", allowed_networks=parse_allowed_networks(""))


@pytest.mark.parametrize("url", [
    "http://012.024.012.005:3000",   # octal: glibc reads 10.20.10.5, another parser might read 12.24.12.5
    "http://0x0a.0x14.0x0a.5",
    "http://10.20.10.0x5",
    "http://10.20.2565",             # short form
    "http://169082629",              # one number
])
def test_ambiguous_numeric_hosts_are_rejected(url):
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url, allowed_networks=parse_allowed_networks(JUICE_SHOP_SUBNETS))


def test_ip_literals_come_back_in_canonical_form():
    allowed = parse_allowed_networks("fd12:3456::/64")
    assert validate_target_url("http://[FD12:3456:0::5]:3000/", allowed_networks=allowed) == "http://[fd12:3456::5]:3000"


@pytest.mark.parametrize("url", [
    "http://[64:ff9b::a9fe:a9fe]/",       # NAT64 around 169.254.169.254
    "http://[64:ff9b::a14:a05]/",         # NAT64 around 10.20.10.5
    "http://[::10.20.10.5]/",             # IPv4 compatible
    "http://[2002:a9fe:a9fe::]/",         # 6to4
    "http://[::ffff:169.254.169.254]/",   # IPv4 mapped
])
def test_ipv6_forms_that_wrap_an_ipv4_address_are_never_targets(url):
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url, allowed_networks=parse_allowed_networks(JUICE_SHOP_SUBNETS))


def test_a_mapped_public_address_is_judged_as_the_ipv4_it_wraps():
    assert validate_target_url("http://[::ffff:93.184.216.34]/") == "http://[::ffff:93.184.216.34]"


def test_a_private_target_must_be_an_ip_literal(monkeypatch):
    # A hostname could be re-resolved by the scanner to somewhere else (DNS rebinding); a literal cannot.
    import ush_core.targets as targets

    monkeypatch.setattr(targets, "_addresses", lambda host: ["10.20.10.5"])
    with pytest.raises(UnsafeTargetError, match="IP address"):
        validate_target_url("http://juice-shop.internal:3000", allowed_networks=parse_allowed_networks(JUICE_SHOP_SUBNETS))
