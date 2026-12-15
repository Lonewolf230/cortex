'''
    A lock that holds across processes and servers, kept in Redis. One holder at a time; it expires on its own if the holder dies.
    The holder is known by a random token, so only it can release or extend the lock: a lock that expired and was taken by someone
    else is not deleted by the old holder when it finally finishes.
'''
import secrets

from cortex.redis_client import r

# both check the token and act in one step, which separate GET and DEL calls could not do safely
_RELEASE = r.register_script("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end")
_EXTEND = r.register_script("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end")


def acquire(key: str, ttl: int) -> str | None:
    '''
        The holder's token, or None when someone else holds the lock. It expires after ttl seconds unless extended.
    '''
    token = secrets.token_hex(16)
    return token if r.set(key, token, nx=True, ex=ttl) else None


def extend(key: str, token: str, ttl: int) -> bool:
    '''
        Restarts the expiry. False when the lock is no longer ours (it expired).
    '''
    return bool(_EXTEND(keys=[key], args=[token, ttl]))


def release(key: str, token: str) -> bool:
    return bool(_RELEASE(keys=[key], args=[token]))
