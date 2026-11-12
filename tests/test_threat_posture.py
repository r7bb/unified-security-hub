"""Threat model rows that live in Terraform and Dockerfiles: T4 (bucket never public) and T6 (workers locked down).

Nothing here can be planned without AWS, so these tests read the HCL text. They catch a setting being removed or
weakened in review; `terraform validate` in CI checks that the files still parse.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TF = ROOT / "infra" / "terraform"


def block(path: Path, header: str) -> str:
    """The text of one HCL block, from its header to the matching closing brace."""
    text = path.read_text()
    start = text.index(header)
    depth = 0
    for i in range(text.index("{", start), len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start:i + 1]
    raise AssertionError(f"unclosed block {header!r} in {path.name}")


def setting(body: str, name: str) -> str:
    match = re.search(rf"^\s*{re.escape(name)}\s*=\s*(.+?)\s*(?:#.*)?$", body, flags=re.M)
    assert match, f"{name} is not set"
    return match.group(1)


@pytest.mark.parametrize("name", ["block_public_acls", "block_public_policy", "ignore_public_acls",
                                  "restrict_public_buckets"])
def test_t4_the_bucket_blocks_every_kind_of_public_access(name):
    body = block(TF / "storage.tf", 'resource "aws_s3_bucket_public_access_block" "artifacts"')
    assert setting(body, "bucket") == "aws_s3_bucket.artifacts.id"
    assert setting(body, name) == "true"


def test_t4_the_bucket_is_encrypted_and_versioned():
    assert setting(block(TF / "storage.tf", 'resource "aws_s3_bucket_server_side_encryption_configuration"'),
                   "sse_algorithm") == '"AES256"'
    assert setting(block(TF / "storage.tf", 'resource "aws_s3_bucket_versioning"'), "status") == '"Enabled"'


def test_t4_uploads_expire():
    body = block(TF / "storage.tf", 'resource "aws_s3_bucket_lifecycle_configuration" "artifacts"')
    assert setting(body, "prefix") == '"uploads/"' and setting(body, "days") == "var.upload_retention_days"


def test_t4_download_links_last_at_most_15_minutes():
    from app.config import settings

    assert 0 < settings.link_ttl_seconds <= 15 * 60


def _worker_task() -> str:
    return block(TF / "ecs.tf", 'resource "aws_ecs_task_definition" "worker"')


def test_t6_worker_containers_have_a_read_only_root_and_only_scratch_is_writable():
    body = _worker_task()
    assert setting(body, "readonlyRootFilesystem") == "true"
    mounts = setting(body, "mountPoints")
    assert 'containerPath = "/scratch"' in mounts and mounts.count("containerPath") == 1


def test_t6_worker_containers_run_as_their_non_root_user():
    assert setting(_worker_task(), "user") == "each.value.user"
    users = re.findall(r'^\s*(\w+)\s*=\s*\{[^}\n]*user\s*=\s*"([^"]+)"', block(TF / "ecs.tf", "worker_defs = {"),
                       flags=re.M)
    assert {name for name, _ in users} == {"sast", "pentest"}
    assert all(user not in ("0", "root") for _, user in users), users


@pytest.mark.parametrize("worker", sorted(p.parent.name for p in (ROOT / "workers").glob("*/Dockerfile")))
def test_t6_every_worker_image_ends_as_a_non_root_user(worker):
    users = re.findall(r"^USER\s+(\S+)", (ROOT / "workers" / worker / "Dockerfile").read_text(), flags=re.M)
    assert users and users[-1] not in ("0", "root"), f"{worker} image runs as {users[-1] if users else 'root'}"


def test_each_checked_terraform_block_appears_exactly_once():
    # block() reads the first match; a second resource with the same header could otherwise be checked instead.
    for path, header in [(TF / "storage.tf", 'resource "aws_s3_bucket_public_access_block" "artifacts"'),
                         (TF / "storage.tf", 'resource "aws_s3_bucket_server_side_encryption_configuration"'),
                         (TF / "storage.tf", 'resource "aws_s3_bucket_versioning"'),
                         (TF / "storage.tf", 'resource "aws_s3_bucket_lifecycle_configuration" "artifacts"'),
                         (TF / "ecs.tf", 'resource "aws_ecs_task_definition" "worker"'),
                         (TF / "ecs.tf", "worker_defs = {")]:
        assert path.read_text().count(header) == 1, header


def test_t6_juice_shop_runs_without_a_task_role():
    # D23: Juice Shop is exploitable by design, so nothing in its task may fetch AWS credentials.
    juice = block(TF / "juice_shop.tf", 'resource "aws_ecs_task_definition" "juice_shop"')
    assert "task_role_arn" not in juice.replace("# No task_role_arn", "")
    facade = block(TF / "juice_shop.tf", 'resource "aws_ecs_task_definition" "juice_proof"')
    assert setting(facade, "task_role_arn") == "local.lab_role_arn"


def test_t6_juice_shop_accepts_traffic_from_the_facade_only():
    text = (TF / "juice_shop.tf").read_text()
    rules = re.findall(r'resource "aws_vpc_security_group_ingress_rule" "(\w+)"', text)
    juice_rules = [r for r in rules if "aws_security_group.juice_shop[0].id" in
                   block(TF / "juice_shop.tf", f'resource "aws_vpc_security_group_ingress_rule" "{r}"')
                   .split("referenced_security_group_id")[0]]
    assert juice_rules == ["juice_shop_from_facade"]
    body = block(TF / "juice_shop.tf", 'resource "aws_vpc_security_group_ingress_rule" "juice_shop_from_facade"')
    assert setting(body, "referenced_security_group_id") == "aws_security_group.juice_proof[0].id"
    assert setting(body, "from_port") == setting(body, "to_port") == "3001"


def test_t6_juice_shop_can_only_reach_the_endpoints_and_has_no_public_address():
    text = (TF / "juice_shop.tf").read_text()
    # Only these two egress rules may name Juice Shop's group, and no rule anywhere opens a CIDR range.
    egress = re.findall(r'resource "aws_vpc_security_group_egress_rule" "(\w+)"', text)
    on_juice = [r for r in egress
                if "aws_security_group.juice_shop[0].id" in block(TF / "juice_shop.tf",
                                                                  f'resource "aws_vpc_security_group_egress_rule" "{r}"')]
    assert sorted(on_juice) == ["facade_to_juice_shop", "target_endpoints", "target_s3"]
    assert "cidr_ipv4" not in text and "cidr_blocks" not in text
    for sg in ("juice_shop", "juice_proof"):
        body = block(TF / "juice_shop.tf", f'resource "aws_security_group" "{sg}"')
        assert "ingress" not in body and "egress" not in body
    assert text.count("assign_public_ip = false") == 2 and "assign_public_ip = true" not in text
    others = [p.name for p in TF.glob("*.tf") if p.name != "juice_shop.tf" and "juice_shop[0]" in p.read_text()]
    assert others == []
