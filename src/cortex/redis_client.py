'''
    The one Redis connection. It holds the sign-in state that has to be revocable: refresh tokens and ended sessions.
'''
from redis import Redis

from cortex.settings import settings

r = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True, socket_timeout=2)
