"""Failures a caller of any provider can catch without knowing which provider it was."""


class DeliveryFailed(RuntimeError):
    """
    An email or a code could not be handed to the provider: it refused, it timed
    out, or it answered with something unexpected. The message is for the logs,
    never for the customer, who is told only to try again.
    """
