import os
import shutil
from typing import Optional

from langchain_community.agent_toolkits import GmailToolkit  # type: ignore


def _prepare_credentials_for_langchain() -> None:
    """
    Ensure LangChain's GmailToolkit can find credentials by copying the file
    specified in GMAIL_CREDENTIALS_FILE to ./credentials.json if needed.
    """
    configured_path = os.getenv("GMAIL_CREDENTIALS_FILE")
    target_path = "credentials.json"
    if configured_path and os.path.exists(configured_path) and not os.path.exists(target_path):
        shutil.copyfile(configured_path, target_path)


def send_email_gmail_api(to_email: str, subject: str, message_text: str, cc_email: Optional[str] = None) -> str:
    """
    Send an email using LangChain's GmailToolkit (OAuth flow on first run).
    Requires a Desktop OAuth client credentials JSON. Place it at ./credentials.json
    or set GMAIL_CREDENTIALS_FILE to its path.
    """
    _prepare_credentials_for_langchain()

    toolkit = GmailToolkit()
    tools = {tool.name: tool for tool in toolkit.get_tools()}
    send_tool = tools.get("gmail_send_message") or tools.get("gmail_send")
    if send_tool is None:
        raise RuntimeError("LangChain Gmail send tool not found. Ensure langchain-community is installed.")

    payload = {
        "to": to_email,
        "subject": subject,
        "message": message_text,
    }
    if cc_email:
        payload["cc"] = cc_email

    result = send_tool.run(payload)
    return str(result)


