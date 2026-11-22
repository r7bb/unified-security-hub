# Owned Juice Shop practice target

B2 supplies a digest-pinned Juice Shop 20.3.0 image and a small verification
facade. Juice Shop listens on 3001; the facade listens on 3000 in the same network
namespace. The facade serves `/.well-known/ush-verification.txt` and forwards
other origin-form requests to the fixed loopback backend. It cannot proxy to
another host. Request bodies and responses are bounded; request logs omit URLs
and headers.

## Local owned-target stack

```bash
# Use a local fixture proof for local testing; no AWS calls:
export JUICE_SHOP_VERIFICATION_TOKEN=ush-local-fixture-proof
docker compose -f workers/juice_shop/compose.yaml up --build -d
# Stop and remove this practice stack afterwards:
docker compose -f workers/juice_shop/compose.yaml down
```

No ports are published. The Docker network is internal and the facade shares the
Juice Shop network namespace. Tests create a separate isolated stack and clean
it up automatically. The vulnerable practice app runs as UID 65532; the facade
is UID 10001 with a read-only root. The application needs its normal writable
runtime storage; it is the target, not a scanner worker.

## AWS handoff for Rohit

Use two private Fargate tasks, with no public IP, no public load balancer and no
host publication (D23):

* **Juice Shop with no task role.** Every container in a task can fetch the task
  role's credentials, and Juice Shop is meant to be exploited. Its security group
  allows port 3001 from the facade's security group only.
* **The facade with the existing LabRole** as its task role, for the S3 proof read.
  Only its port 3000 is reachable, from the API security group (ownership
  verification) and the pentest security group. Its backend address must point at
  the Juice Shop task instead of `127.0.0.1:3001`; that small change ships with
  the deployment.

`infra/terraform/juice_shop.tf` builds exactly this behind `enable_juice_shop = true` (which needs
`enable_private_workers = true`); push the images with `scripts/push_images.sh juice juice-proof`.

For deployment, configure the facade with `JUICE_SHOP_PROOF_BUCKET` equal to the
existing artifacts bucket and `JUICE_SHOP_PROOF_KEY` equal to
`targets/juice-shop-verification.txt`. Leave the local static-token variable
unset. This object is public ownership proof, not an API password or AWS secret.

1. Start the target task and obtain its private IP.
2. Register `http://<private-ip>:3000` through `/api/targets`. D13 requires an IP
   literal inside the allowed private subnets.
3. Put the returned ownership token into the proof object with SSE AES256. Read
   it from a local file rather than embedding its value in a shell command:

   ```bash
   aws s3 cp /path/to/proof.txt s3://<artifacts-bucket>/targets/juice-shop-verification.txt --sse AES256
   ```

4. Call the API verification route, then submit a pentest with that `target_id`.
   The worker reads the same object and rechecks the live token before ZAP starts.

The facade reads the proof object on each verification request, so publishing or
rotating a proof does not replace the task and change its registered IP. If the
task is replaced, re-register its new private IP and publish the new proof.
Do not configure both static and S3 proof sources.

Give the target access to the existing S3 gateway endpoint and artifact bucket;
no extra SSM endpoint or NAT gateway is required for the proof. Starting the
private target service adds metered Fargate cost, so enable it only for the demo
session and include it in session teardown. No AWS resources or fixed-cost
network components are added by this PR.

Source: [versioned Juice Shop release](https://github.com/juice-shop/juice-shop/releases/tag/v20.3.0).
