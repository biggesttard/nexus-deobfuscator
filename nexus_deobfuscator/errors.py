"""Error types shared by every stage.

``RecoveryError`` signals invalid input or an unsupported wrapper. Stages raise
it instead of returning partial or guessed results.
"""

class RecoveryError(ValueError):
    """Invalid input or an unsupported wrapper, with no partial-success result."""
