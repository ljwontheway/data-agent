"""Current user for API routes.

Internal SSO is not part of this build. Routes still depend on this function
so they keep receiving a user id.
"""


async def get_current_user() -> dict:
    return {"user_id": "local", "username": "开发者", "roles": ["admin"]}
