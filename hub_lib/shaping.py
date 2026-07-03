"""LLM-facing result shaping shared by the MCP server and the bot agent."""
from .errors import AuthError, HubError

REAUTH_HINT = ("Session cookies are missing or expired. The user must re-login via the "
               "brightspace-student-hub skill's login flow and re-export cookies.")


def safe_result(fn):
    """Run fn(); convert hub errors into structured payloads the model can act on."""
    try:
        return fn()
    except AuthError as e:
        return {"error": "auth", "service": e.service, "message": str(e), "hint": REAUTH_HINT}
    except HubError as e:
        return {"error": "hub", "message": str(e)}


def shape_announcements(envelope, limit):
    """Cap rows for LLM consumption; a full term is ~230 rows / 96KB."""
    total = len(envelope["data"])
    envelope["data"] = envelope["data"][:limit]
    envelope["total_available"] = total
    envelope["truncated"] = total > limit
    return envelope


def shape_grades(envelope, compact):
    """compact drops per-question evaluation rows but keeps instructor feedback."""
    if compact:
        for row in envelope["data"]:
            row.pop("evaluations", None)
    return envelope
