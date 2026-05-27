class BagelError(Exception):
    """Base class for BAGEL runtime errors."""


# Alias for backward compatibility
BAGELError = BagelError


class SchemaValidationError(BagelError):
    """Structured model output failed schema validation."""


class SandboxPolicyError(BagelError):
    """Sandbox policy rejected an operation."""


class BudgetExceededError(BagelError):
    """Runtime budget partitioning blocked an action."""


class EventStoreError(BagelError):
    """Error in the event store subsystem."""


class SandboxError(BagelError):
    """General sandbox execution error."""


class ProbeError(BagelError):
    """Error during probe execution."""


class RevisionError(BagelError):
    """Error during belief revision."""


class ModelGatewayError(BagelError):
    """Error communicating with the model gateway."""


class IdentityMismatchError(BagelError):
    """Detected identity mismatch between belief and revision."""
