from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Autorise seulement les utilisateurs dont le rôle est dans la liste."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied  # affiche une erreur 403
            return view(request, *args, **kwargs)
        return wrapper
    return decorator