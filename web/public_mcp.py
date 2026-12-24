"""The railway tools for outside MCP clients, such as Claude. Google sign-in comes first, through OAuth.

FastMCP stands between the client and Google. It gives each client a token of its own, made for this
server alone, and keeps Google's token to itself, encrypted. The data is the same made-up data as on the page.
"""
import asyncio
import inspect
from types import SimpleNamespace

from cryptography.fernet import Fernet
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from key_value.aio.stores.firestore import (
    FirestoreStore,
    FirestoreV1CollectionSanitizationStrategy,
    FirestoreV1KeySanitizationStrategy,
)
from key_value.aio.wrappers.encryption import FernetEncryptionWrapper
from mcp.types import ToolAnnotations

from railway import agents, mcp_server

from . import people

EMAIL = "https://www.googleapis.com/auth/userinfo.email"
MONTH = 30 * 24 * 3600


def door(url: str, client_secret: str, storage=None) -> GoogleProvider:
    return GoogleProvider(
        client_id=people.client_id(), client_secret=client_secret, base_url=url, required_scopes=["openid", EMAIL],
        jwt_signing_key=people.key("mcp tokens"), cache_ttl_seconds=300, client_registration_ttl_seconds=MONTH,
        client_storage=FernetEncryptionWrapper(
            key_value=storage or FirestoreStore(key_sanitization_strategy=FirestoreV1KeySanitizationStrategy(),
                                                collection_sanitization_strategy=FirestoreV1CollectionSanitizationStrategy()),
            fernet=Fernet(people.storage_key())))


def build(url: str, auth, minute, daily) -> FastMCP:
    """Offer every tool that the agents have. The one that confirms a change is not among them."""
    server = FastMCP("Railway demo", auth=auth, instructions=(
        "Made-up railway data for a demo. Try PNR 2342, train 12301 or ticket 12345. "
        "A booking, change or cancellation is only prepared here. The person confirms it on the demo page."))

    def offer(name: str) -> None:
        tool = getattr(mcp_server, name)
        signature = inspect.signature(tool)
        takes = [p for p in signature.parameters.values() if p.name != "ctx"]
        changes = len(takes) < len(signature.parameters) and name != "track_complaint_status"

        async def call(**given):
            person = people.from_google(get_access_token().claims)
            broken = minute.refusal(person.id)
            if not broken:
                broken, _ = await daily.refusal(person.id)
            if broken:
                raise ToolError(f"The limit is {broken['rule']}. Try again in {broken['wait']} seconds.")
            if len(takes) < len(signature.parameters):
                given["ctx"] = SimpleNamespace(headers={mcp_server.CHAT_HEADER: person.id})
            result = await asyncio.to_thread(tool, **given)  # a database read must not hold up the page
            if result.pop("change_id", None):
                result["message"] = (f"{result['message'].removesuffix(' Type CONFIRM to go ahead.')} Nothing has changed "
                                     f"yet. Ask the person to open {url}, sign in with the same Google account and "
                                     "press Confirm within 10 minutes.")
            return result

        call.__name__, call.__doc__ = name, f"{tool.__doc__} Demo data only."
        call.__signature__ = signature.replace(parameters=[
            p.replace(kind=inspect.Parameter.KEYWORD_ONLY) for p in takes])
        call.__annotations__ = {**{p.name: p.annotation for p in takes}, "return": dict}
        server.tool(call, annotations=ToolAnnotations(readOnlyHint=not changes, destructiveHint=False, openWorldHint=False))

    for _, names in agents.SPECIALISTS.values():
        for name in names:
            offer(name)
    return server
