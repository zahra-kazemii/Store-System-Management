from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

MANAGER = 'manager'


def role_required(*roles):
    """Allow access only to the listed roles. Login is required first and
    the manager role is always allowed."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            # Require login first
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            # Manager always allowed, otherwise the role must be listed
            if request.user.role == MANAGER or request.user.role in roles:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied
        return _wrapped
    return decorator
