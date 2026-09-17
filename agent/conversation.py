import json
import uuid

from agent.brain import AIBrain
from agent.model_adapter import ModelResponseError, validate_model_response
from agent.tool_schema import TOOLS
from agent.tool_router import execute_tool, serialize_tool_result
from memory.shared_memory import (
    save_conversation_turn,
    load_conversation_history,
)

_MAX_HISTORY = 40  # in-memory cap (oldest non-system messages trimmed first)
_MAX_TOOL_ROUNDS = 8


class AgentConversation:

    def __init__(self, session_id: str = None):
        self.brain = AIBrain()
        self.session_id = session_id or str(uuid.uuid4())

        # Load persisted history for this session, or start fresh
        persisted = load_conversation_history(self.session_id)
        if persisted:
            self.history = persisted
            # Ensure system prompt is always first
            if not self.history or self.history[0].get("role") != "system":
                self.history.insert(0, {"role": "system", "content": self.brain.system_prompt})
        else:
            self.history = [{"role": "system", "content": self.brain.system_prompt}]
            save_conversation_turn(self.session_id, "system", self.brain.system_prompt)

    def run(self, user_message: str) -> str:
        self.history.append({"role": "user", "content": user_message})
        save_conversation_turn(self.session_id, "user", user_message)

        # Trim in-memory history (keep system prompt + last _MAX_HISTORY messages)
        if len(self.history) > _MAX_HISTORY + 1:
            self.history = self.history[:1] + self.history[-_MAX_HISTORY:]

        for _ in range(_MAX_TOOL_ROUNDS):
            try:
                response = self.brain.adapter.complete(self.history, TOOLS)
                validate_model_response(response)
            except (RuntimeError, ModelResponseError):
                return "The model could not return a valid response. Please try again."
            message = response.choices[0].message

            if message.tool_calls:
                self.history.append(message)

                for tool_call in message.tool_calls:
                    fn_name = tool_call.function.name
                    try:
                        args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        args = {}

                    result = execute_tool(fn_name, args)
                    serialized = serialize_tool_result(result)

                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": serialized,
                    })
                    # Persist tool result as assistant-side context
                    save_conversation_turn(
                        self.session_id, "tool",
                        json.dumps({"tool": fn_name, "result": serialized}),
                    )
            else:
                answer = message.content or ""
                self.history.append({"role": "assistant", "content": answer})
                save_conversation_turn(self.session_id, "assistant", answer)
                return answer

            return "The model reached the tool execution limit. Please try again."
