"""Shared HTTP helpers used by the gateway and the API modules."""


class Fail(Exception):
    """An expected API error with an HTTP status code and a safe message."""

    def __init__(self, code, msg, extra=None):
        super().__init__(msg)
        self.code, self.msg = code, msg
        self.extra = extra or {}


def need(cond, code, msg):
    if not cond:
        raise Fail(code, msg)


class Reply:
    """A binary HTTP response (download, document preview) instead of JSON."""

    def __init__(self, data, content_type, filename=None, inline=False):
        self.data, self.content_type, self.filename, self.inline = data, content_type, filename, inline

    def disposition(self):
        if not self.filename:
            return "inline" if self.inline else "attachment"
        safe = "".join(ch for ch in self.filename if ch.isalnum() or ch in "._- ").strip() or "download"
        kind = "inline" if self.inline else "attachment"
        return f'{kind}; filename="{safe}"'
