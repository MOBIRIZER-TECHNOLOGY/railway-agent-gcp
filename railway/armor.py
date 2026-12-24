"""Google's Model Armor, checking each question before the agents and each answer after them.

Off unless RAILWAY_ARMOR names a template: projects/PROJECT/locations/REGION/templates/NAME.
When it is on and does not answer, the message is refused, so a fault never opens the door.
"""
import asyncio
import logging
import os

PARTS = {"question": ("sanitizeUserPrompt", "userPromptData"), "answer": ("sanitizeModelResponse", "modelResponseData")}
log = logging.getLogger("railway")


def _matched(result) -> bool:
    if isinstance(result, dict):
        return result.get("matchState") == "MATCH_FOUND" or any(_matched(v) for v in result.values())
    return False


class Armor:
    def __init__(self, template: str | None = None, session=None):
        self.template = template or os.getenv("RAILWAY_ARMOR", "")
        self._session = session

    def _post(self, side: str, text: str) -> dict:
        if not self._session:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession

            credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            self._session = AuthorizedSession(credentials)
        method, field = PARTS[side]
        region = self.template.split("/")[3]
        answer = self._session.post(f"https://modelarmor.{region}.rep.googleapis.com/v1/{self.template}:{method}",
                                    json={field: {"text": text}}, timeout=5)
        answer.raise_for_status()
        return answer.json()["sanitizationResult"]

    async def check(self, side: str, text: str) -> dict:
        """Say whether the text may go on: passed, refused, unavailable or off."""
        step = {"where": f"Model Armor, {side}", "result": "off"}
        if not self.template:
            return step
        try:
            result = await asyncio.to_thread(self._post, side, text)
            if result["filterMatchState"] == "MATCH_FOUND":
                found = [name for name, detail in (result.get("filterResults") or {}).items() if _matched(detail)]
                return {**step, "result": "refused", "found": found}
            done = result.get("invocationResult") == "SUCCESS"
            return {**step, "result": "passed" if done else "unavailable"}
        except Exception as error:  # the log gets the type and never the text
            log.error("Model Armor failed: %s", type(error).__name__)
            return {**step, "result": "unavailable"}
