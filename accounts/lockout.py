MAX_ATTEMPTS = 5


def register_failed_attempt(user):
    """Increase the failed attempt counter and lock the account at MAX_ATTEMPTS."""
    user.failed_login_attempts += 1
    if user.failed_login_attempts >= MAX_ATTEMPTS:
        user.is_active = False
    user.save(update_fields=['failed_login_attempts', 'is_active'])


def reset_attempts(user):
    """Reset the failed attempt counter after a successful login."""
    if user.failed_login_attempts:
        user.failed_login_attempts = 0
        user.save(update_fields=['failed_login_attempts'])
