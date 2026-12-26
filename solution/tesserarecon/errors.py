class CliError(Exception):
    """A contract error: one JSON line on stderr and a stable exit status."""

    def __init__(self, code, message, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code

    def as_dict(self):
        return {"code": self.code, "message": self.message}
