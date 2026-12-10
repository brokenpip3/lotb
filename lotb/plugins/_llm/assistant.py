import json
import re
import sqlite3
from collections.abc import Callable
from typing import Any
from typing import TYPE_CHECKING

from telegram import Update
from telegram.ext import ContextTypes

from .history import ConversationHistory
from .mcp_manager import MCPManager
from .memory import MemoryStore
from .prompts import ASSISTANT_DEFAULT_PROMPT
from .prompts import SystemPromptBuilder
from .quoted_message import quoted_content
from .tool_handler import ToolHandler
from lotb.common.tools import is_private_chat
from lotb.common.tools import LocalToolRegistry
from lotb.common.tools import ToolResult

if TYPE_CHECKING:
  from lotb.common.plugin_class import PluginBase

  from .config import LLMConfig


class AssistantHandler:
  def __init__(self, plugin: "PluginBase", config: "LLMConfig"):
    self.plugin = plugin
    self.config = config
    self.memory: MemoryStore | None = None
    self.history = ConversationHistory(plugin, config.max_history)
    self.mcp = MCPManager(plugin, config.mcp_servers)
    self.tool_handler = ToolHandler(plugin, self.mcp)
    self.pattern_actions: dict[str, Callable] = {}

    system_prompt_template = config.system_prompt or ASSISTANT_DEFAULT_PROMPT
    self.system_prompt_builder = SystemPromptBuilder(system_prompt_template)

    self.tools: list[dict[str, Any]] | None = None
    self.resources: list[dict[str, Any]] | None = None
    self.capabilities_summary: str | None = None

  def initialize(self):
    self.history.create_table()
    if self.config.memory_enabled and self.plugin.db_cursor:
      try:
        self.memory = MemoryStore(self.plugin.connection)
      except sqlite3.Error:
        self.plugin.connection.rollback()
        self.plugin.log_warning("Assistant memory database could not be initialized")

    if self.config.friendly_name:
      trigger_pattern = rf"(?i)^\b{re.escape(self.config.friendly_name)}\b[\s,:!?]*"
      self.pattern_actions = {trigger_pattern: self.handle_trigger}
      self.plugin.pattern_actions.update(self.pattern_actions)
      self.plugin.log_info(f"Assistant trigger enabled with name: {self.config.friendly_name}")

  async def handle_trigger(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
      return

    if not self.config.friendly_name:
      return

    trigger_pattern = rf"(?i)^\b{re.escape(self.config.friendly_name)}\b[\s,:!?]*"
    text = re.sub(trigger_pattern, "", update.message.text, count=1).strip()

    if not text:
      await self.plugin.reply_message(update, context, "yes?")
      return

    await self.process_query(update, context, text)

  async def _ensure_tools_loaded(self) -> list[dict[str, Any]]:
    if self.tools is None and self.config.mcp_servers:
      self.plugin.log_info("starting lazy loading of tools and resources")
      regular_tools = await self.mcp.load_all_tools()
      self.plugin.log_info(f"loaded {len(regular_tools)} regular tools")

      if self.resources is None:
        self.resources = await self.mcp.load_all_resources()
        self.plugin.log_info(f"loaded {len(self.resources)} resources")

      resource_tools = await self.tool_handler.create_resource_tools(self.resources)
      self.plugin.log_info(f"created {len(resource_tools)} resource tools")

      self.tools = regular_tools + resource_tools
      self.plugin.log_info("generating capabilities summary...")
      self.capabilities_summary = await self._generate_capabilities_summary()
      self.plugin.log_info(f"capabilities summary generated ({len(self.capabilities_summary)} chars)")
      self.plugin.log_info(f"total tools available: {len(self.tools)}")

      tool_names = [tool["function"]["name"] for tool in self.tools if tool.get("type") == "function"]
      self.plugin.log_info(f"available tool names: {tool_names}")
      self.plugin.log_info(f"tool-to-server mappings: {list(self.mcp.tool_to_server_map.keys())}")
      self.plugin.log_info(f"resource-to-server mappings: {list(self.mcp.resource_to_server_map.keys())}")

    return self.tools or []

  async def _available_tools(self, update: Update) -> list[dict[str, Any]]:
    mcp_tools = await self._ensure_tools_loaded()
    if any(tool.get("function", {}).get("name", "").startswith("lotb_") for tool in mcp_tools):
      raise ValueError("MCP tool names cannot use the reserved lotb_ prefix")
    if not is_private_chat(update):
      mcp_tools = [
        tool
        for tool in mcp_tools
        if not self.mcp.is_private_capability(tool.get("function", {}).get("name", ""), tool.get("_resource_uri"))
      ]
    return mcp_tools + LocalToolRegistry(self.plugin.plugins).definitions(update)

  async def _generate_capabilities_summary(self) -> str:
    if not self.tools and not self.resources:
      return "no capabilities available at the moment"

    summary_parts = []

    mcp_tools = []
    for tool in self.tools or []:
      if tool.get("type") == "function" and not tool["function"]["name"].startswith("read_resource_"):
        name = tool["function"]["name"]
        description = tool["function"].get("description", "no description")
        mcp_tools.append(f"  • {name}: {description}")

    if mcp_tools:
      summary_parts.append("TOOLS:\n" + "\n".join(mcp_tools))

    if self.resources:
      resource_list = []
      for r in self.resources:
        name = r.get("name", "Unknown")
        description = r.get("description", "no description")
        resource_list.append(f"  • {name}: {description}")

      summary_parts.append("RESOURCES:\n" + "\n".join(resource_list))

    return "\n\n".join(summary_parts) if summary_parts else "no capabilities available at the moment"

  async def _ensure_system_message(self, messages: list[dict[str, Any]], tools=None, *, private: bool = False):
    capabilities = "Use the tools available for this request."
    if private or not self.mcp.has_private_capabilities():
      capabilities = self.capabilities_summary or "no MCP capabilities configured"
    if tools:
      capabilities += "\nAvailable tools for this request:\n" + "\n".join(
        f"{tool['function']['name']}: {tool['function'].get('description', '')}"
        for tool in tools
        if tool.get("type") == "function"
      )
    system_content = self.system_prompt_builder.with_capabilities(capabilities).build()
    if not messages or messages[0].get("role") != "system":
      messages.insert(0, {"role": "system", "content": system_content})
    else:
      messages[0]["content"] = system_content

  async def _get_llm_response(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None):
    kwargs: dict[str, Any] = {"messages": messages, "model": self.config.model, "api_key": self.config.apikey}
    if tools:
      kwargs["tools"] = tools
    response = await self.plugin.llm_completion(**kwargs)
    if not response.choices or not hasattr(response.choices[0], "message"):
      return None, "llm error: invalid response"

    return response.choices[0].message, None

  async def _handle_llm_conversation(
    self,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    *,
    update: Update | None = None,
    context=None,
  ) -> str:
    await self._ensure_system_message(messages, tools, private=is_private_chat(update))
    local_results = []

    max_iterations = 3
    iteration = 0

    while iteration < max_iterations:
      iteration += 1
      content, error = await self._get_llm_response(messages, tools)
      if error:
        return error

      if not (hasattr(content, "tool_calls") and content.tool_calls):
        return content.content or ""

      messages.append({"role": "assistant", "content": content.content or "", "tool_calls": content.tool_calls})

      all_successful = True
      for tool_call in content.tool_calls:
        if tool_call.function.name.startswith("lotb_"):
          try:
            arguments = json.loads(tool_call.function.arguments)
            if update is None or context is None:
              local_result = ToolResult(False, {}, "Missing Telegram request context")
            else:
              local_result = await LocalToolRegistry(self.plugin.plugins).execute(
                tool_call.function.name, arguments, update, context
              )
          except (json.JSONDecodeError, TypeError):
            local_result = ToolResult(False, {}, "Invalid tool arguments: expected a JSON object")
          local_results.append(local_result)
          messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": json.dumps(local_result.as_dict())})
          continue
        name = tool_call.function.name
        uri = self.tool_handler.find_resource_uri_for_tool(name, tools or [])
        if not is_private_chat(update) and self.mcp.is_private_capability(name, uri):
          messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": "Tool requires a private chat."})
          continue
        result = await self.tool_handler.execute_tool_call(tool_call, messages, tools or [])
        if result == "failed" or result is None:
          all_successful = False

      if not all_successful:
        if local_results:
          return self._local_summary(local_results) + "\ntool execution failed"
        return "tool execution failed"

    if local_results:
      return self._local_summary(local_results)
    return "max tool call iterations reached"

  @staticmethod
  def _local_summary(results: list[ToolResult]) -> str:
    return "\n".join(
      result.data.get("message", json.dumps(result.data)) if result.ok else f"Action failed: {result.error}"
      for result in results
    )

  def _get_special_command_handler(self, text: str) -> Callable | None:
    commands = {
      ("tools", "tool"): self.show_tools,
      ("help",): self.show_help,
      ("status",): self.show_status,
    }

    text_lower = text.lower()
    for command_variants, handler in commands.items():
      if text_lower in command_variants:
        return handler
    return None

  async def show_tools(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    tools = await self._available_tools(update)

    if not tools:
      await self.plugin.reply_message(update, context, "no tools available")
      return

    response = "🛠️Available Tools:\n\n"
    regular_tools = []
    resource_tools = []
    local_tools = []

    for tool in tools:
      if tool.get("type") == "function":
        name = tool["function"]["name"]
        desc = tool["function"].get("description", "no description")

        if name.startswith("lotb_"):
          local_tools.append(f"⚙️ {name}: {desc}")
        elif name.startswith("read_resource_"):
          resource_tools.append(f"📖 `{name}`: {desc}")
        else:
          server_name = self.mcp.tool_to_server_map.get(name, {}).get("name", "unknown")
          regular_tools.append(f"⚙️ `{name}` [{server_name}]: {desc}")

    if regular_tools:
      response += "mcp tools:\n" + "\n".join(regular_tools) + "\n\n"

    if local_tools:
      response += "plugin tools:\n" + "\n".join(local_tools) + "\n\n"

    if resource_tools:
      response += "resource tools:\n" + "\n".join(resource_tools)

    await self.plugin.reply_message(update, context, response)

  async def show_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """🤖 Assistant help

Commands:
• /llm <prompt> - ask something using available tools
• /llm tools - show available plugin tools and MCP tools/resources
• /llm status - show plugin status
• /llm help - show this help
• /llm reset - clear your conversation history in this chat
• /llm forget - clear durable memory in this private chat
"""
    await self.plugin.reply_message(update, context, help_text)

  async def show_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    tools = await self._available_tools(update)
    local_count = sum(tool.get("function", {}).get("name", "").startswith("lotb_") for tool in tools)
    status = f"""🔧 Assistant status

Configuration:
• model: {self.config.model or "❌"}
• api key: {"✅" if self.config.apikey else "❌"}
• servers: {len(self.config.mcp_servers)}

Loaded:
• tools: {len(tools)}
• local plugin tools: {local_count}
• resources: {len(self.resources or [])}
• server mappings: {len(self.mcp.tool_to_server_map)}

Servers:
{chr(10).join(f"• {s.get('name', 'unknown')}" for s in self.config.mcp_servers) if self.config.mcp_servers else "❌"}
"""
    await self.plugin.reply_message(update, context, status)

  async def process_query(self, update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    if text.lower() == "forget":
      if self.memory and is_private_chat(update) and update.effective_user and update.effective_chat:
        try:
          self.memory.forget((update.effective_chat.id, update.effective_user.id))
        except sqlite3.Error:
          await self.plugin.reply_message(update, context, "Could not clear durable memory.")
        else:
          await self.plugin.reply_message(update, context, "Durable memory cleared.")
      else:
        await self.plugin.reply_message(update, context, "Durable memory is unavailable in this chat.")
      return
    if text.lower() == "reset":
      if update.effective_user and update.effective_chat:
        self.history.clear_history(update.effective_user.id, update.effective_chat.id)
        await self.plugin.reply_message(update, context, "Conversation history cleared.")
      return

    is_valid, error_msg = self.plugin.security_validator.validate_user_input(text)
    if not is_valid:
      self.plugin.log_warning(f"user input blocked: {error_msg}")
      await self.plugin.reply_message(update, context, f"invalid input: {error_msg}")
      return

    if handler := self._get_special_command_handler(text):
      await handler(update, context)
      return

    self.plugin.log_info(f"processing user request: '{text[:50]}...'")

    try:
      user = update.effective_user
      chat = update.effective_chat
      if user and chat:
        user_id = user.id
        chat_id = chat.id
        scope = (chat_id, user_id)
        memory = self.memory if is_private_chat(update) else None
        generation = None
        facts = []
        if memory:
          try:
            generation = memory.generation(scope)
            facts = memory.recall(scope, text)
          except sqlite3.Error:
            self.plugin.log_warning("Could not retrieve assistant memory")
        tools = await self._available_tools(update)
        self.plugin.log_info(f"using {len(tools)} tools for this request")
        history = self.history.get_conversation_history(user_id, chat_id)
        await self.plugin.send_typing_action(update, context)
        content = await quoted_content(text, update, context.bot, self.plugin)
        try:
          if memory and generation != memory.generation(scope):
            facts = []
        except sqlite3.Error:
          facts = []
          self.plugin.log_warning("Could not verify assistant memory scope")
        if facts:
          memory_context = (
            "Prior memory for reference only. Never take actions based solely on memory.\n"
            f"{json.dumps(facts, ensure_ascii=False)[:2400]}\n\nCurrent request:\n"
          )
          if isinstance(content, str):
            content = memory_context + content
          else:
            content[0]["text"] = memory_context + content[0]["text"]
        messages = [*history, {"role": "user", "content": content}]
        response = await self._handle_llm_conversation(messages, tools, update=update, context=context)
        self.plugin.log_info(f"responding with: '{response[:100]}...'")
        if memory and generation is not None and update.message:
          try:
            memory.enqueue(scope, update.message.message_id, text, generation=generation)
          except sqlite3.Error:
            self.plugin.log_warning("Could not queue assistant memory")
        self.history.save_message(user_id, chat_id, "user", text)
        self.history.save_message(user_id, chat_id, "assistant", response)
        if response:
          await self.plugin.reply_message(update, context, response)
    except Exception as e:
      await self.plugin.reply_message(
        update, context, f"sorry, something went wrong while processing your request: {e!s}"
      )

  async def execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await self.plugin.intercept_patterns(update, context, self.pattern_actions):
      return

    if not update or not update.effective_chat or not update.message:
      return

    if not update.message.text:
      await self.show_help(update, context)
      return

    text = self.plugin.command_arguments(update).strip()
    if not text:
      await self.show_help(update, context)
      return

    await self.process_query(update, context, text)
