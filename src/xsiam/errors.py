class Error(Exception):
    """Only safe, authored messages cross the agent boundary."""

    def __init__(self, code: str, message: str = "Operation could not be completed"):
        self.code, self.message = code, message
        super().__init__(message)
