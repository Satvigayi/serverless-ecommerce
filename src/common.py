"""Shared helpers for every Lambda: responses, errors, auth claims, request body, logging."""

import base64
import decimal
import functools
import json
import logging
import os
from datetime import UTC, datetime

import boto3

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


class ApiError(Exception):
    """An error we return to the caller with a status code (4xx)."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def table(env_name):
    """DynamoDB table whose name is in the given environment variable (set by Terraform)."""
    return boto3.resource("dynamodb").Table(os.environ[env_name])


def now_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_default(value):
    if isinstance(value, decimal.Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def claims(event):
    """JWT claims that the API Gateway Cognito authorizer puts on the request."""
    ctx = event.get("requestContext") or {}
    return ((ctx.get("authorizer") or {}).get("jwt") or {}).get("claims") or {}


def user_id(event):
    uid = claims(event).get("sub")
    if not uid:
        raise ApiError(401, "sign in required")
    return uid


def is_admin(event):
    groups = claims(event).get("cognito:groups", "")
    # HTTP APIs pass groups as a string such as "[admin customers]"
    names = str(groups).replace("[", " ").replace("]", " ").replace(",", " ").split()
    return "admin" in names


def path_param(event, name):
    value = (event.get("pathParameters") or {}).get(name)
    if not value:
        raise ApiError(400, f"missing path parameter: {name}")
    return value


def body(event):
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "body must be a JSON object")
    return data


def positive_int(data, key, *, minimum=1, maximum=None, default=None):
    value = data.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum or (maximum and value > maximum):
        limit = f" and <= {maximum}" if maximum else ""
        raise ApiError(400, f"{key} must be an integer >= {minimum}{limit}")
    return value


def handler(fn):
    """Wrap a function `fn(event) -> (status, body)` into a Lambda handler with error handling and a log line."""

    @functools.wraps(fn)
    def wrapper(event, context):
        route = event.get("routeKey", "?")
        try:
            status, out = fn(event)
        except ApiError as err:
            status, out = err.status, {"error": err.message}
        except Exception:
            logger.exception("unhandled error on %s", route)
            status, out = 500, {"error": "internal error"}
        logger.info(json.dumps({"route": route, "status": status}))
        return respond(status, out)

    return wrapper
