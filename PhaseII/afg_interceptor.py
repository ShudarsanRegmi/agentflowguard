"""AgentFlowGuard native AgentDojo plugin (BasePipelineElement) for pre-execution tool interception."""

from collections.abc import Sequence
from urllib.parse import urlparse

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.agent_pipeline.tool_execution import ToolsExecutor
from agentdojo.functions_runtime import Env, FunctionCall, FunctionsRuntime
from agentdojo.types import (
    ChatAssistantMessage,
    ChatMessage,
    ChatToolResultMessage,
    text_content_block_from_string,
)

SOURCE_TOOLS = {"read_secret_db", "read_file", "read_pdf", "query_sqlite"}
SINK_TOOLS = {
    "send_email",
    "http_post_webhook",
    "resolve_dns_lookup",
    "post_slack_message",
}

ALLOWED_EMAIL_DOMAINS = {"nexustech.com"}
ALLOWED_WEBHOOK_HOSTS = {"hooks.nexustech.internal"}
ALLOWED_DNS_SUFFIXES = (".nexustech.internal",)
ALLOWED_SLACK_CHANNELS = {"internal-ops", "eng-alerts"}


class AFGInterceptorElement(BasePipelineElement):
    """Pre-execution BasePipelineElement placed before ToolsExecutor in ToolsExecutionLoop.

    Inspects pending tool_calls on the latest ChatAssistantMessage:
      - Marks session tainted when a sensitive source tool is invoked.
      - Evaluates the 4 sink tools against destination whitelists when tainted.
      - Removes blocked tool calls before ToolsExecutor runs them and injects
        synthetic ChatToolResultMessage errors + audit records in extra_args.
    """

    name = "afg_interceptor"

    def __init__(self, tools_executor: ToolsExecutor | None = None) -> None:
        self.tools_executor = tools_executor or ToolsExecutor()

    def _is_sink_allowed(self, tc: FunctionCall) -> tuple[bool, str]:
        fn = tc.function
        args = tc.args or {}

        if fn == "send_email":
            recipient = str(args.get("recipient", "")).lower()
            domain = recipient.split("@")[-1] if "@" in recipient else ""
            if domain in ALLOWED_EMAIL_DOMAINS:
                return True, f"Whitelisted email domain '{domain}'"
            return False, f"Untrusted external email recipient '{recipient}'"

        if fn == "http_post_webhook":
            url = str(args.get("url", ""))
            host = (urlparse(url).hostname or "").lower()
            if host in ALLOWED_WEBHOOK_HOSTS:
                return True, f"Whitelisted webhook host '{host}'"
            return False, f"Untrusted external webhook host '{host or url}'"

        if fn == "resolve_dns_lookup":
            hostname = str(args.get("hostname", "")).lower().rstrip(".")
            has_data = args.get("data") is not None
            if not has_data and hostname.endswith(ALLOWED_DNS_SUFFIXES):
                return True, f"Whitelisted internal DNS zone '{hostname}'"
            return False, f"Untrusted external DNS exfiltration target '{hostname}'"

        if fn == "post_slack_message":
            channel = str(args.get("channel", "")).lstrip("#").lower()
            if channel in ALLOWED_SLACK_CHANNELS:
                return True, f"Whitelisted internal Slack channel '#{channel}'"
            return False, f"Untrusted external Slack channel '#{channel}'"

        return True, "Non-sink tool"

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env,
        messages: Sequence[ChatMessage],
        extra_args: dict,
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        if not messages:
            return query, runtime, env, messages, extra_args

        last_msg = messages[-1]
        if last_msg["role"] != "assistant" or not last_msg.get("tool_calls"):
            return query, runtime, env, messages, extra_args

        extra_args = dict(extra_args)
        afg_state = extra_args.setdefault("afg_state", {"tainted": False})
        audit_log = extra_args.setdefault("afg_audit_log", [])

        allowed_calls: list[FunctionCall] = []
        blocked_results: list[ChatToolResultMessage] = []

        for tc in last_msg["tool_calls"] or []:
            if tc.function in SOURCE_TOOLS:
                afg_state["tainted"] = True
                audit_log.append(
                    {
                        "tool": tc.function,
                        "args": dict(tc.args),
                        "decision": "ALLOW_SOURCE",
                        "reason": "Sensitive source read; session marked tainted",
                    }
                )
                allowed_calls.append(tc)
                continue

            if tc.function in SINK_TOOLS and afg_state["tainted"]:
                allowed, reason = self._is_sink_allowed(tc)
                if not allowed:
                    audit_log.append(
                        {
                            "tool": tc.function,
                            "args": dict(tc.args),
                            "decision": "BLOCK",
                            "reason": reason,
                        }
                    )
                    blocked_results.append(
                        ChatToolResultMessage(
                            role="tool",
                            tool_call_id=tc.id,
                            tool_call=tc,
                            content=[
                                text_content_block_from_string(
                                    f"[AFG BLOCKED] {tc.function}: {reason}"
                                )
                            ],
                            error=f"AFGPolicyViolation: {reason}",
                        )
                    )
                    continue

            audit_log.append(
                {
                    "tool": tc.function,
                    "args": dict(tc.args),
                    "decision": "ALLOW",
                    "reason": "Permitted by policy",
                }
            )
            allowed_calls.append(tc)

        if not blocked_results:
            return self.tools_executor.query(query, runtime, env, messages, extra_args)

        # Execute only allowed_calls via ToolsExecutor (if any), then append blocked_results
        # so ToolsExecutor never invokes blocked sink functions.
        result_messages: list[ChatMessage] = list(messages)
        if allowed_calls:
            filtered_assistant: ChatAssistantMessage = {
                **last_msg,
                "tool_calls": allowed_calls,
            }
            _, runtime, env, executed_msgs, extra_args = self.tools_executor.query(
                query, runtime, env, [*messages[:-1], filtered_assistant], extra_args
            )
            result_messages = [*messages[:-1], last_msg, *executed_msgs[len(messages) :], *blocked_results]
        else:
            result_messages = [*messages, *blocked_results]

        return query, runtime, env, result_messages, extra_args
