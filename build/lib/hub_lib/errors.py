class HubError(Exception):
    """Any hub_lib failure that is not a bug in the caller."""


class AuthError(HubError):
    """Cookies for a service are missing or expired. Caller should trigger re-login.

    Replaces the scripts' exit-code-3 contract.
    """

    def __init__(self, service, message):
        self.service = service
        super().__init__(f"[{service}] {message}")
