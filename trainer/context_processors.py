from django.conf import settings


def google_auth(request):
    return {'google_oauth_enabled': settings.GOOGLE_OAUTH_ENABLED}
