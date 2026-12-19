"""SAIG large-model gateway (OpenAI-compatible chat completions), called only from the server.

Everything that leaves the machine goes through here: one client with central settings
(models, timeouts, concurrency, rate limit, retries), error classification, request ids and
redacted logs. Nothing in this package runs unless a user explicitly asks for it; the local
OCR conclusion is never changed by a model answer.
"""
