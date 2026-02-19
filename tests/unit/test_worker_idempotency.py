import pytest

from workers.lock import acquire_lock, release_lock


class FakeRedis:
    def __init__(self):
        self.values = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def get(self, key):
        return self.values.get(key)

    async def delete(self, key):
        self.values.pop(key, None)


@pytest.mark.asyncio
async def test_distributed_lock_is_idempotent():
    redis = FakeRedis()
    token1 = await acquire_lock(redis, "lock:1", 30)
    token2 = await acquire_lock(redis, "lock:1", 30)

    assert token1 is not None
    assert token2 is None

    await release_lock(redis, "lock:1", token1)
    token3 = await acquire_lock(redis, "lock:1", 30)
    assert token3 is not None
