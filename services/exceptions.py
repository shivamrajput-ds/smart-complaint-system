class ServiceError(Exception):
    """Base class for errors that are safe to show to the user."""

class AuthError(ServiceError): pass
class PermissionDenied(ServiceError): pass
class NotFoundError(ServiceError): pass
class ValidationFailure(ServiceError): pass
