from functools import wraps

from flask import abort
from flask_login import current_user


def role_required(*role_names):
    expected_roles = {role_name.strip().casefold() for role_name in role_names}

    def decorator(view_function):
        @wraps(view_function)
        def wrapped(*args, **kwargs):
            role = getattr(current_user, "role", None)
            actual_role = role.role_name.strip().casefold() if role else ""
            if actual_role not in expected_roles:
                abort(403)
            return view_function(*args, **kwargs)

        return wrapped

    return decorator
