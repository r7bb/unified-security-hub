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
    assert setting(body, "bucket") == "data.aws_s3_bucket.artifacts.id"
    assert setting(body, name) == "true"


def test_t4_the_bucket_is_encrypted_and_versioned():
    assert setting(block(TF / "storage.tf", 'resource "aws_s3_bucket_server_side_encryption_configuration"'),
                   "sse_algorithm") == '"AES256"'
    assert setting(block(TF / "storage.tf", 'resource "aws_s3_bucket_versioning"'), "status") == '"Enabled"'


@pytest.mark.parametrize("kind", ["aws_s3_bucket_server_side_encryption_configuration", "aws_s3_bucket_versioning",
                                  "aws_s3_bucket_lifecycle_configuration", "aws_s3_bucket_cors_configuration"])
def test_t4_bucket_settings_apply_only_to_a_bucket_this_account_owns(kind):
    body = block(TF / "storage.tf", f'resource "{kind}" "artifacts"')
    assert setting(body, "expected_bucket_owner") == "data.aws_caller_identity.current.account_id"


def test_t4_the_bootstrap_checks_ownership_and_blocks_public_access_first():
    """D24: the bucket names are predictable, so every call must refuse a bucket another account owns."""
    script = (TF.parents[1] / "scripts" / "bootstrap_state.sh").read_text()
    calls = re.findall(r"aws s3api (head-bucket|put-[a-z-]+)[^\n]*", script)
    assert set(calls) == {"head-bucket", "put-public-access-block", "put-bucket-versioning", "put-bucket-encryption"}
    for line in re.findall(r"aws s3api (?:head-bucket|put-[a-z-]+)[^\n]*", script):
        assert '--expected-bucket-owner "$ACCOUNT"' in line, line
    assert script.index("put-public-access-block") < script.index("put-bucket-versioning")
    assert 'ensure_bucket "ush-tfstate-$ACCOUNT"' in script and 'ensure_bucket "ush-artifacts-$ACCOUNT"' in script


def test_t4_only_the_console_origin_may_post_uploads():
    """Browsers may only POST presigned uploads, from the console behind the ALB or a listed origin, never `*`."""
    body = block(TF / "storage.tf", 'resource "aws_s3_bucket_cors_configuration" "artifacts"')
    assert setting(body, "allowed_methods") == '["POST"]'
    assert setting(body, "allowed_origins") == "local.upload_origins"
    origins = setting(block(TF / "storage.tf", "locals"), "upload_origins")
    assert '"*"' not in origins and "aws_lb.api[0].dns_name" in origins
    assert "can(regex(" in block(TF / "variables.tf", 'variable "upload_origins"')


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


@pytest.mark.parametrize("worker", sorted(p.parent.name for p in (ROOT / "workers").glob("*/Dockerfile")))
def test_t6_a_worker_that_writes_to_scratch_declares_it_a_volume_owned_by_its_user(worker):
    # Fargate creates the /scratch bind mount as root with mode 0755 and copies the image directory's owner only when
    # the Dockerfile declares VOLUME, so without it the non root worker gets PermissionError on its first write.
    lines = (ROOT / "workers" / worker / "Dockerfile").read_text().splitlines()
    made = [i for i, line in enumerate(lines) if re.match(r"RUN\b.*\bmkdir\b.*\s/scratch\b", line)]
    if not made:
        pytest.skip(f"{worker} does not create /scratch")
    volumes = [i for i, line in enumerate(lines) if re.match(r'VOLUME\s+\["/scratch"\]\s*$', line)]
    chowns = [i for i in made if "chown" in lines[i]]
    assert chowns, f"{worker} must chown /scratch to its user"
    assert volumes and volumes[0] > max(made), f"{worker} must declare VOLUME [\"/scratch\"] after creating it"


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
