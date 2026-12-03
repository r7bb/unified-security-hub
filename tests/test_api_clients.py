"""The API's AWS clients are sized for a burst of scan starts (A8)."""

from app import store


def test_each_client_pools_enough_connections_for_a_burst():
    """boto3 pools 10 connections per client by default; a burst of 20 starts makes about 20 calls to each service."""
    for client in (store._s3, store._sqs, store._ddb.meta.client):
        assert client.meta.config.max_pool_connections >= store.AWS_MAX_POOL_CONNECTIONS >= 20
