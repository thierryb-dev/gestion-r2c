from .permissions import PERMISSIONS, user_has_club_permission


def permissions_menu(request):
    return {'can_club': {code: user_has_club_permission(request.user, code) for code in PERMISSIONS}}
