import json
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

from lotb.plugins._llm.prompts import SIMPLE_LLM_ROLE
from lotb.plugins.llm import Plugin


@pytest.fixture
def mock_simple_config():
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {"model": "closed-ai-gpt44", "apikey": "soon-I-will-be-leaked", "friendlyname": "Dino"},
    "core.database": ":memory:",
  }.get(key, default)
  return config


@pytest.fixture
def mock_assistant_config():
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {
      "model": "openMai",
      "apikey": "yes",
      "friendlyname": "Dino",
      "assistant": True,
      "mcpservers": [
        {"name": "free-money-mcp-server", "url": "http://test", "auth_value": "my-incredible-auth"},
        {"name": "mcp-server-avengers", "url": "http://test2", "auth_value": "my-incredible-auth"},
      ],
    },
    "core.database": ":memory:",
  }.get(key, default)
  return config


@pytest.fixture
def simple_plugin(mock_simple_config):
  plugin = Plugin()
  plugin.set_config(mock_simple_config)
  plugin.initialize()
  return plugin


@pytest.fixture
def assistant_plugin(mock_assistant_config):
  plugin = Plugin()
  plugin.set_config(mock_assistant_config)
  plugin.initialize()
  return plugin


@pytest.mark.asyncio
async def test_simple_mode_initialization(simple_plugin):
  assert simple_plugin.name == "llm"
  assert simple_plugin.config_handler.model == "closed-ai-gpt44"
  assert simple_plugin.config_handler.apikey == "soon-I-will-be-leaked"
  assert simple_plugin.config_handler.assistant_mode is False
  assert simple_plugin.handler is not None


@pytest.mark.asyncio
async def test_simple_llm_success(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "/llm hello my dear assistant"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "Hello Boss, how is going?"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)) as mock_llm,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()) as mock_typing,
  ):
    await simple_plugin.execute(mock_update, mock_context)
    mock_llm.assert_called_once_with(
      messages=[{"role": "system", "content": SIMPLE_LLM_ROLE}, {"role": "user", "content": "hello my dear assistant"}],
      model="closed-ai-gpt44",
      api_key="soon-I-will-be-leaked",
    )
    mock_typing.assert_called_once_with(mock_update, mock_context)
    mock_update.message.reply_text.assert_called_once_with("Hello Boss, how is going?")


@pytest.mark.asyncio
async def test_simple_llm_api_error(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "/llm hello my dear assistant"
  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(side_effect=Exception("Test error"))),
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.execute(mock_update, mock_context)
    reply = mock_update.message.reply_text.call_args[0][0]
    assert "LLM error" in reply
    assert "Test error" in reply


@pytest.mark.asyncio
async def test_simple_llm_missing_query(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "/llm"
  await simple_plugin.execute(mock_update, mock_context)
  mock_update.message.reply_text.assert_called_once_with("Please provide a query")


@pytest.mark.asyncio
async def test_simple_llm_with_quoted_message(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "/llm explain this"
  mock_update.message.reply_to_message = MagicMock()
  mock_update.message.reply_to_message.text = "The mitochondria is the powerhouse of the cell"

  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "Hello Boss, how is going?"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)) as mock_llm,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.execute(mock_update, mock_context)
    mock_llm.assert_called_once_with(
      messages=[
        {"role": "system", "content": SIMPLE_LLM_ROLE},
        {"role": "user", "content": "explain this\n\nQuoted message:\nThe mitochondria is the powerhouse of the cell"},
      ],
      model="closed-ai-gpt44",
      api_key="soon-I-will-be-leaked",
    )


@pytest.mark.asyncio
async def test_simple_message_history_rotation(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "/llm message1"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "response1"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)),
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    for i in range(1, 5):
      mock_update.message.text = f"/llm message{i}"
      mock_response.choices[0].message.content = f"response{i}"
      await simple_plugin.execute(mock_update, mock_context)

    history = simple_plugin.handler.history.get_conversation_history(4815162342, 996699)
    assert len(history) == 3

    contents = [msg["content"] for msg in history]
    assert "message4" in contents
    assert "response4" in contents


@pytest.mark.asyncio
async def test_trigger_with_hey(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "Dino, what's the weather?"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "It's sunny!"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)) as mock_llm,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.execute(mock_update, mock_context)
    mock_llm.assert_called_once()
    call_args = mock_llm.call_args
    assert call_args[1]["messages"][1]["content"] == "what's the weather?"
    mock_update.message.reply_text.assert_called_once_with("It's sunny!")


@pytest.mark.asyncio
async def test_trigger_with_comma(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "Dino, tell me a joke"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[
    0
  ].message.content = "do you know that it's 5 year since the last time that Juventus won the serie A?"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)) as mock_llm,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.execute(mock_update, mock_context)
    mock_llm.assert_called_once()
    call_args = mock_llm.call_args
    assert call_args[1]["messages"][1]["content"] == "tell me a joke"


@pytest.mark.asyncio
async def test_trigger_case_insensitive(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "DINO: help me with my fire calculation"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "How can I help?"

  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)) as mock_llm,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.execute(mock_update, mock_context)
    mock_llm.assert_called_once()
    call_args = mock_llm.call_args
    assert call_args[1]["messages"][1]["content"] == "help me with my fire calculation"


@pytest.mark.asyncio
async def test_trigger_with_no_query(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "Dino!"
  await simple_plugin.execute(mock_update, mock_context)
  mock_update.message.reply_text.assert_called_once_with("yes?")


@pytest.mark.asyncio
async def test_trigger_with_punctuation(mock_update, mock_context, simple_plugin):
  test_cases = [("Dino! help", "help"), ("Dino? what's up", "what's up"), ("Dino: do something", "do something")]

  for message_text, expected_query in test_cases:
    # Clear history before each test case
    user_id = mock_update.effective_user.id
    chat_id = mock_update.effective_chat.id
    simple_plugin.handler.history.clear_history(user_id, chat_id)

    mock_update.message.text = message_text
    mock_update.message.reply_text.reset_mock()

    with (
      patch(
        "lotb.common.plugin_class.PluginBase.llm_completion",
        new=AsyncMock(return_value=MagicMock(choices=[MagicMock(message=MagicMock(content="OK"))])),
      ) as mock_llm,
      patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
    ):
      await simple_plugin.execute(mock_update, mock_context)
      call_args = mock_llm.call_args
      assert call_args[1]["messages"][1]["content"] == expected_query


@pytest.mark.asyncio
async def test_trigger_not_partial_match(mock_update, mock_context, simple_plugin):
  mock_update.message.text = "giardino what's up"
  result = await simple_plugin.intercept_patterns(mock_update, mock_context, simple_plugin.handler.pattern_actions)
  assert result is False


@pytest.mark.asyncio
async def test_trigger_disabled(mock_update, mock_context):
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {"model": "gpt-4", "apikey": "test-key"},
    "core.database": ":memory:",
  }.get(key, default)

  plugin = Plugin()
  plugin.set_config(config)
  plugin.initialize()

  mock_update.message.text = "Dino, hello"
  mock_response = MagicMock()
  mock_response.choices = [MagicMock()]
  mock_response.choices[0].message.content = "Hi!"

  with patch(
    "lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(return_value=mock_response)
  ) as mock_llm:
    await plugin.execute(mock_update, mock_context)
    mock_llm.assert_not_called()


@pytest.mark.asyncio
async def test_assistant_mode_initialization(assistant_plugin):
  assert assistant_plugin.name == "llm"
  assert assistant_plugin.config_handler.model == "openMai"
  assert assistant_plugin.config_handler.apikey == "yes"
  assert assistant_plugin.config_handler.assistant_mode is True
  assert len(assistant_plugin.config_handler.mcp_servers) == 2
  assert assistant_plugin.handler is not None


@pytest.mark.asyncio
async def test_assistant_help_command(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm help"
  await assistant_plugin.execute(mock_update, mock_context)
  reply_text = mock_update.message.reply_text.call_args[0][0]
  assert "🤖 Assistant help" in reply_text
  assert "/llm <prompt>" in reply_text


@pytest.mark.asyncio
async def test_assistant_tools_command(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm tools"
  with patch.object(assistant_plugin.handler, "_ensure_tools_loaded", new_callable=AsyncMock) as mock_load:
    mock_load.return_value = []
    await assistant_plugin.execute(mock_update, mock_context)
    mock_load.assert_called()
    mock_update.message.reply_text.assert_called()


@pytest.mark.asyncio
async def test_assistant_status_command(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm status"
  with patch.object(assistant_plugin.handler, "_ensure_tools_loaded", new_callable=AsyncMock) as mock_load:
    mock_load.return_value = []
    await assistant_plugin.execute(mock_update, mock_context)
    mock_load.assert_called()
    reply_text = mock_update.message.reply_text.call_args[0][0]
    assert "🔧 Assistant status" in reply_text


@pytest.mark.asyncio
async def test_assistant_query(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm question without a real answer"
  with (
    patch.object(assistant_plugin.handler, "_ensure_tools_loaded", new=AsyncMock(return_value=[])),
    patch.object(assistant_plugin.handler, "_handle_llm_conversation", new_callable=AsyncMock) as mock_handle,
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    mock_handle.return_value = "test response"
    await assistant_plugin.execute(mock_update, mock_context)
    mock_handle.assert_called()
    mock_update.message.reply_text.assert_called_with("test response")


@pytest.mark.asyncio
async def test_assistant_blocked_input(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm <script>alert('xss')</script>"
  await assistant_plugin.execute(mock_update, mock_context)
  reply_text = mock_update.message.reply_text.call_args[0][0]
  assert "invalid input" in reply_text.lower()


@pytest.mark.asyncio
async def test_assistant_ensure_tools_loaded(assistant_plugin):
  with (
    patch.object(assistant_plugin.handler.mcp, "load_all_tools", new_callable=AsyncMock) as mock_tools,
    patch.object(assistant_plugin.handler.mcp, "load_all_resources", new_callable=AsyncMock) as mock_resources,
    patch.object(assistant_plugin.handler.tool_handler, "create_resource_tools", new_callable=AsyncMock) as mock_create,
  ):
    mock_tools.return_value = []
    mock_resources.return_value = []
    mock_create.return_value = []
    await assistant_plugin.handler._ensure_tools_loaded()
    mock_tools.assert_called()
    mock_resources.assert_called()


@pytest.mark.asyncio
async def test_assistant_handle_llm_conversation(assistant_plugin):
  messages = [{"role": "user", "content": "test"}]
  with patch.object(assistant_plugin.handler, "_get_llm_response", new_callable=AsyncMock) as mock_llm:
    mock_response = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = "test response"
    mock_choice.message.tool_calls = None
    mock_response.choices = [mock_choice]
    mock_llm.return_value = (mock_choice.message, None)
    response = await assistant_plugin.handler._handle_llm_conversation(messages)
    assert response == "test response"


@pytest.mark.asyncio
async def test_assistant_tool_call_blocked(assistant_plugin):
  tool_call = MagicMock()
  tool_call.function.name = "exec_shell"
  tool_call.function.arguments = "{}"
  tool_call.id = "call_id"
  messages = []

  await assistant_plugin.handler.tool_handler.execute_tool_call(tool_call, messages, [])
  assert "security error" in messages[0]["content"].lower()


@pytest.mark.asyncio
async def test_assistant_tool_call_valid_mcp(assistant_plugin):
  tool_call = MagicMock()
  tool_call.function.name = "valid_tool"
  tool_call.function.arguments = json.dumps({"arg1": "value1"})
  tool_call.id = "call_id"
  messages = []

  assistant_plugin.handler.mcp.tool_to_server_map = {"valid_tool": {"name": "test-server"}}
  assistant_plugin.handler.tool_handler.call_tool_from_session = AsyncMock(return_value="tool result")

  await assistant_plugin.handler.tool_handler.execute_tool_call(tool_call, messages, [])
  assert messages[0]["role"] == "tool"
  assert messages[0]["content"] == "tool result"


@pytest.mark.asyncio
async def test_assistant_tool_call_resource(assistant_plugin):
  tool_call = MagicMock()
  tool_call.function.name = "read_resource_mind"
  tool_call.function.arguments = "{}"
  tool_call.id = "call_id"
  messages = []
  tools = [{"type": "function", "function": {"name": "read_resource_mind"}, "_resource_uri": "uri1"}]

  assistant_plugin.handler.tool_handler.read_resource = AsyncMock(return_value="resource content")

  await assistant_plugin.handler.tool_handler.execute_tool_call(tool_call, messages, tools)
  assert messages[0]["content"] == "resource content"


@pytest.mark.asyncio
async def test_assistant_tool_call_invalid_json(assistant_plugin):
  tool_call = MagicMock()
  tool_call.function.name = "valid_tool"
  tool_call.function.arguments = "{invalid_json"
  tool_call.id = "call_id"
  messages = []

  await assistant_plugin.handler.tool_handler.execute_tool_call(tool_call, messages, [])
  assert "invalid tool arguments" in messages[0]["content"].lower()


@pytest.mark.asyncio
async def test_assistant_llm_conversation_with_tool_calls(assistant_plugin):
  messages = [{"role": "user", "content": "question"}]

  tool_call = MagicMock()
  tool_call.function.name = "test_tool"
  tool_call.function.arguments = json.dumps({})
  tool_call.id = "call_id"

  first_message = MagicMock()
  first_message.content = None
  first_message.tool_calls = [tool_call]

  second_message = MagicMock()
  second_message.content = "final answer"
  second_message.tool_calls = None

  assistant_plugin.handler._get_llm_response = AsyncMock(side_effect=[(first_message, None), (second_message, None)])
  assistant_plugin.handler.tool_handler.execute_tool_call = AsyncMock(
    side_effect=lambda tc, msgs, tools: (
      msgs.append({"role": "tool", "tool_call_id": tc.id, "content": "result"}) or "continue"
    )
  )

  response = await assistant_plugin.handler._handle_llm_conversation(messages)
  assert response == "final answer"


@pytest.mark.asyncio
async def test_assistant_llm_conversation_max_iterations(assistant_plugin):
  messages = [{"role": "user", "content": "test"}]
  tool_call = MagicMock()
  tool_call.function.name = "test_tool"
  tool_call.function.arguments = json.dumps({})
  tool_call.id = "call_id"

  llm_message = MagicMock()
  llm_message.content = None
  llm_message.tool_calls = [tool_call]

  assistant_plugin.handler._get_llm_response = AsyncMock(return_value=(llm_message, None))
  assistant_plugin.handler.tool_handler.execute_tool_call = AsyncMock(return_value="continue")

  response = await assistant_plugin.handler._handle_llm_conversation(messages)
  assert "max tool call iterations" in response


@pytest.mark.asyncio
async def test_assistant_show_status(assistant_plugin, mock_update, mock_context):
  assistant_plugin.handler.tools = [{"type": "function", "function": {"name": f"tool{i}"}} for i in range(3)]
  assistant_plugin.handler.resources = [1]
  assistant_plugin.handler.mcp.tool_to_server_map = {"tool1": "server1"}

  await assistant_plugin.handler.show_status(mock_update, mock_context)
  reply_text = mock_update.message.reply_text.call_args[0][0]
  assert "openMai" in reply_text
  assert "✅" in reply_text


@pytest.mark.asyncio
async def test_assistant_show_tools(assistant_plugin, mock_update, mock_context):
  assistant_plugin.handler.tools = [
    {"type": "function", "function": {"name": "test_tool", "description": "test desc"}},
    {"type": "function", "function": {"name": "read_resource_mind", "description": "read resource"}},
  ]
  assistant_plugin.handler.mcp.tool_to_server_map = {"test_tool": {"name": "test-server"}}

  await assistant_plugin.handler.show_tools(mock_update, mock_context)
  reply_text = mock_update.message.reply_text.call_args[0][0]
  assert "test_tool" in reply_text
  assert "test desc" in reply_text


@pytest.mark.asyncio
async def test_assistant_capabilities_summary_empty(assistant_plugin):
  assistant_plugin.handler.tools = []
  assistant_plugin.handler.resources = []
  summary = await assistant_plugin.handler._generate_capabilities_summary()
  assert "no capabilities available" in summary


@pytest.mark.asyncio
async def test_assistant_capabilities_summary_with_tools(assistant_plugin):
  assistant_plugin.handler.tools = [{"type": "function", "function": {"name": "test_tool", "description": "test"}}]
  assistant_plugin.handler.resources = []
  summary = await assistant_plugin.handler._generate_capabilities_summary()
  assert "TOOLS" in summary
  assert "test_tool" in summary


@pytest.mark.asyncio
async def test_config_validation_warnings(caplog):
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {},  # Missing everything
    "core.database": ":memory:",
  }.get(key, default)

  plugin = Plugin()
  plugin.set_config(config)
  plugin.initialize()
  assert "missing api key" in caplog.text.lower()
  assert "missing model" in caplog.text.lower()


@pytest.mark.asyncio
async def test_config_assistant_mode_no_servers_warning(caplog):
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {"model": "gpt-4", "apikey": "test", "assistant": True, "mcpservers": []},
    "core.database": ":memory:",
  }.get(key, default)

  plugin = Plugin()
  plugin.set_config(config)
  plugin.initialize()
  assert "no mcp servers" not in caplog.text.lower()


@pytest.mark.asyncio
async def test_history_save_and_get(simple_plugin, mock_update):
  user_id = mock_update.effective_user.id
  chat_id = mock_update.effective_chat.id
  history = simple_plugin.handler.history

  history.save_message(user_id, chat_id, "user", "test message")
  history.save_message(user_id, chat_id, "assistant", "test response")

  retrieved = history.get_conversation_history(user_id, chat_id)
  assert len(retrieved) == 2
  assert retrieved[0]["content"] == "test message"
  assert retrieved[1]["content"] == "test response"


@pytest.mark.asyncio
async def test_history_truncation(simple_plugin, mock_update):
  user_id = mock_update.effective_user.id
  chat_id = mock_update.effective_chat.id
  history = simple_plugin.handler.history

  long_content = "x" * 3000
  history.save_message(user_id, chat_id, "user", long_content)

  retrieved = history.get_conversation_history(user_id, chat_id)
  assert len(retrieved[0]["content"]) == 2000


@pytest.mark.asyncio
async def test_history_rotation(simple_plugin, mock_update):
  user_id = mock_update.effective_user.id
  chat_id = mock_update.effective_chat.id
  history = simple_plugin.handler.history

  for i in range(5):
    history.save_message(user_id, chat_id, "user", f"message{i}")

  retrieved = history.get_conversation_history(user_id, chat_id)
  assert len(retrieved) == 3
  assert "message2" in retrieved[0]["content"]


@pytest.mark.asyncio
async def test_tool_handler_read_resource_content_types(assistant_plugin):
  handler = assistant_plugin.handler.tool_handler
  session = MagicMock()
  server_cfg = {"name": "juve_store", "url": "http://juventus.com", "auth_value": "finoallafine"}

  mock_result = MagicMock()
  mock_content = MagicMock()
  mock_content.text = "Forza Juve"
  del mock_content.blob
  mock_result.contents = [mock_content]
  session.read_resource = AsyncMock(return_value=mock_result)

  with patch("lotb.plugins._llm.mcp_manager.MCPSessionManager.session_context") as mock_ctx:
    mock_ctx.return_value.__aenter__.return_value = session

    assistant_plugin.handler.mcp.resource_to_server_map = {"juve://stadium": server_cfg}

    mock_ctx.return_value.__aenter__.return_value = session

    res = await handler.read_resource("juve://stadium")
    assert res == "Forza Juve"
    session.read_resource.assert_awaited_once_with("juve://stadium")

    mock_content_blob = MagicMock()
    mock_content_blob.blob = "trophy_image_blob"
    del mock_content_blob.text
    mock_result.contents = [mock_content_blob, mock_content]
    res = await handler.read_resource("juve://stadium")
    assert res == "Forza Juve"

    mock_content_other = MagicMock()
    del mock_content_other.text
    del mock_content_other.blob
    mock_content_other.__str__.return_value = "scudetto"
    mock_result.contents = [mock_content_other]
    res = await handler.read_resource("juve://stadium")
    assert res == "scudetto"


@pytest.mark.asyncio
async def test_tool_handler_call_tool_content_types(assistant_plugin):
  handler = assistant_plugin.handler.tool_handler
  session = MagicMock()
  server_cfg = {"name": "allianz_stadium", "url": "http://test", "auth_value": "token"}
  assistant_plugin.handler.mcp.tool_to_server_map = {"buy_ticket": server_cfg}

  with patch("lotb.plugins._llm.mcp_manager.MCPSessionManager.session_context") as mock_ctx:
    mock_ctx.return_value.__aenter__.return_value = session

    mock_result = MagicMock()
    mock_item = MagicMock()
    mock_item.text = "Ticket purchased"
    mock_result.content = [mock_item]
    session.call_tool = AsyncMock(return_value=mock_result)

    res = await handler.call_tool("buy_ticket", {})
    assert res == "Ticket purchased"

    mock_result.content = MagicMock()
    mock_result.content.text = "Season pass"
    session.call_tool = AsyncMock(return_value=mock_result)

    res = await handler.call_tool("buy_ticket", {})
    assert res == "Season pass"

    session.call_tool = AsyncMock(return_value="Sold out")
    res = await handler.call_tool("buy_ticket", {})
    assert res == "Sold out"


@pytest.mark.asyncio
async def test_tool_handler_create_resource_tools_naming(assistant_plugin):
  handler = assistant_plugin.handler.tool_handler
  resources = [
    {"uri": "juve://history", "name": "History.txt"},
    {"uri": "juve://players", "name": "Del-Piero"},
  ]

  tools = await handler.create_resource_tools(resources)
  assert len(tools) == 2
  assert tools[0]["function"]["name"] == "read_resource_History_txt"
  assert tools[1]["function"]["name"] == "read_resource_Del_Piero"


@pytest.mark.asyncio
async def test_mcp_manager_list_methods(assistant_plugin):
  manager = assistant_plugin.handler.mcp
  session = MagicMock()
  server_cfg = {"name": "continassa", "url": "http://test", "auth_value": "token"}

  mock_response = MagicMock()
  mock_res = MagicMock()
  mock_res.uri = "juve://training_center"
  mock_res.name = "Training Schedule"
  mock_res.description = "Daily training"
  mock_res.mimeType = "text/plain"
  mock_response.resources = [mock_res]
  session.list_resources = AsyncMock(return_value=mock_response)

  with patch("lotb.plugins._llm.mcp_manager.MCPSessionManager.session_context") as mock_ctx:
    mock_ctx.return_value.__aenter__.return_value = session

    resources = await manager.list_resources(server_cfg)
    assert len(resources) == 1
    assert resources[0]["uri"] == "juve://training_center"


@pytest.mark.asyncio
async def test_simple_llm_handler_process_query_error(simple_plugin, mock_update, mock_context):
  with (
    patch("lotb.common.plugin_class.PluginBase.llm_completion", new=AsyncMock(side_effect=Exception("Referee Error"))),
    patch("lotb.common.plugin_class.PluginBase.send_typing_action", new=AsyncMock()),
  ):
    await simple_plugin.handler.process_query(mock_update, mock_context, "query")
    mock_update.message.reply_text.assert_called()
    assert "LLM error: Referee Error" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_assistant_handler_process_query_error(assistant_plugin, mock_update, mock_context):
  with patch.object(assistant_plugin.handler, "_ensure_tools_loaded", side_effect=Exception("VAR Check Failed")):
    await assistant_plugin.handler.process_query(mock_update, mock_context, "query")
    mock_update.message.reply_text.assert_called()
    assert "something went wrong" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("plugin_fixture", ["simple_plugin", "assistant_plugin"])
@pytest.mark.parametrize("message", ["/llm reset", "Dino, reset"])
async def test_reset_history(plugin_fixture, message, request, mock_update, mock_context):
  plugin = request.getfixturevalue(plugin_fixture)
  history = plugin.handler.history
  user_id = mock_update.effective_user.id
  chat_id = mock_update.effective_chat.id
  history.save_message(user_id, chat_id, "user", "forget this")
  history.save_message(user_id + 1, chat_id, "user", "other user")
  history.save_message(user_id, chat_id + 1, "user", "other chat")
  mock_update.message.text = message

  with (
    patch.object(plugin, "llm_completion", new_callable=AsyncMock) as completion,
    patch("lotb.plugins._llm.assistant.AssistantHandler._ensure_tools_loaded", new_callable=AsyncMock) as load_tools,
  ):
    await plugin.execute(mock_update, mock_context)

  assert history.get_conversation_history(user_id, chat_id) == []
  assert history.get_conversation_history(user_id + 1, chat_id)[0]["content"] == "other user"
  assert history.get_conversation_history(user_id, chat_id + 1)[0]["content"] == "other chat"
  completion.assert_not_awaited()
  load_tools.assert_not_awaited()
  mock_update.message.reply_text.assert_awaited_once_with("Conversation history cleared.")


@pytest.mark.asyncio
async def test_assistant_quoted_message(assistant_plugin, mock_update, mock_context):
  mock_update.message.text = "/llm explain this"
  mock_update.message.reply_to_message = MagicMock()
  mock_update.message.reply_to_message.text = "The quoted message"
  with (
    patch.object(assistant_plugin.handler, "_ensure_tools_loaded", new=AsyncMock(return_value=[])),
    patch.object(
      assistant_plugin.handler, "_handle_llm_conversation", new=AsyncMock(return_value="Explanation")
    ) as conversation,
    patch.object(assistant_plugin, "send_typing_action", new_callable=AsyncMock),
  ):
    await assistant_plugin.execute(mock_update, mock_context)

  conversation.assert_awaited_once_with(
    [{"role": "user", "content": "explain this\n\nQuoted message:\nThe quoted message"}],
    [],
    update=mock_update,
    context=mock_context,
  )


@pytest.mark.asyncio
async def test_assistant_local_reminder_without_mcp(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.remindme import Plugin as ReminderPlugin

  assistant_plugin.config_handler.mcp_servers = []
  reminder = ReminderPlugin()
  reminder.set_config(assistant_plugin.config)
  reminder.initialize()
  assistant_plugin.set_plugins({"llm": assistant_plugin, "remindme": reminder})
  mock_update.message.message_id = 42
  mock_update.effective_user.username = "tester"
  mock_update.message.text = "Dino, remind me in ten minutes to check the oven"
  call = SimpleNamespace(
    id="local-call",
    function=SimpleNamespace(
      name="lotb_remindme_create", arguments=json.dumps({"amount": 10, "unit": "m", "message": "Check the oven"})
    ),
  )
  first = SimpleNamespace(content=None, tool_calls=[call])
  final = SimpleNamespace(content="Reminder created", tool_calls=[])
  with (
    patch.object(
      assistant_plugin.handler, "_get_llm_response", new=AsyncMock(side_effect=[(first, None), (final, None)])
    ) as completion,
    patch.object(assistant_plugin, "send_typing_action", new_callable=AsyncMock),
  ):
    await assistant_plugin.execute(mock_update, mock_context)
  mock_context.job_queue.run_once.assert_called_once()
  assert reminder.db_cursor.execute("SELECT message, chat_id, user_id FROM reminders").fetchone() == (
    "Check the oven",
    mock_update.effective_chat.id,
    mock_update.effective_user.id,
  )
  messages, tools = completion.call_args.args
  assert any(tool["function"]["name"] == "lotb_remindme_create" for tool in tools)
  tool_result = next(message for message in messages if message["role"] == "tool")
  assert tool_result["tool_call_id"] == "local-call"
  assert json.loads(tool_result["content"])["ok"]


@pytest.mark.asyncio
async def test_assistant_local_delete_bypasses_mcp_blocklist(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.notes import Plugin as NotesPlugin

  assistant_plugin.config_handler.mcp_servers = []
  notes = NotesPlugin()
  notes.set_config(assistant_plugin.config)
  notes.initialize()
  notes.admin_ids = [mock_update.effective_user.id]
  notes.execute_query("INSERT INTO notes (user_id, note) VALUES (?, ?)", (mock_update.effective_user.id, "Delete me"))
  assistant_plugin.set_plugins({"notes": notes})
  call = SimpleNamespace(
    id="delete-call", function=SimpleNamespace(name="lotb_notes_delete", arguments='{"note_id": 1}')
  )
  first = SimpleNamespace(content=None, tool_calls=[call])
  final = SimpleNamespace(content="Deleted", tool_calls=[])
  with patch.object(
    assistant_plugin.handler, "_get_llm_response", new=AsyncMock(side_effect=[(first, None), (final, None)])
  ):
    await assistant_plugin.handler._handle_llm_conversation([], [], update=mock_update, context=mock_context)
  assert notes.db_cursor.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_assistant_sends_saved_media_without_mcp(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.image import Plugin as ImagePlugin

  assistant_plugin.config_handler.mcp_servers = []
  image = ImagePlugin()
  image.set_config(assistant_plugin.config)
  image.initialize()
  image.save_image(mock_update.effective_chat.id, "celebration", "saved-gif", "gif")
  assistant_plugin.set_plugins({"image": image})
  mock_update.message.text = "Dino, send the celebration GIF"
  mock_context.bot.send_animation = AsyncMock()
  call = SimpleNamespace(
    id="media-call",
    function=SimpleNamespace(
      name="lotb_image_send", arguments=json.dumps({"name": "celebration", "media_type": "gif"})
    ),
  )
  first = SimpleNamespace(content=None, tool_calls=[call])
  final = SimpleNamespace(content="", tool_calls=[])
  with (
    patch.object(
      assistant_plugin.handler, "_get_llm_response", new=AsyncMock(side_effect=[(first, None), (final, None)])
    ) as completion,
    patch.object(assistant_plugin.handler.mcp, "load_all_tools", new_callable=AsyncMock) as mcp,
    patch.object(assistant_plugin, "send_typing_action", new_callable=AsyncMock),
  ):
    await assistant_plugin.execute(mock_update, mock_context)
  mcp.assert_not_awaited()
  mock_context.bot.send_animation.assert_awaited_once_with(chat_id=mock_update.effective_chat.id, animation="saved-gif")
  mock_update.message.reply_text.assert_not_awaited()
  tool_result = next(item for item in completion.call_args.args[0] if item["role"] == "tool")
  assert json.loads(tool_result["content"])["sent_message"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", ["{invalid", '{"note_id":true}', '{"note_id":1,"user_id":7}'])
async def test_invalid_local_calls_do_not_reach_mcp(arguments, assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.notes import Plugin as NotesPlugin

  notes = NotesPlugin()
  notes.set_config(assistant_plugin.config)
  notes.initialize()
  notes.admin_ids = [mock_update.effective_user.id]
  assistant_plugin.set_plugins({"notes": notes})
  messages = []
  first = SimpleNamespace(
    content=None,
    tool_calls=[
      SimpleNamespace(id="bad-call", function=SimpleNamespace(name="lotb_notes_delete", arguments=arguments))
    ],
  )
  final = SimpleNamespace(content="Invalid request", tool_calls=[])
  with (
    patch.object(
      assistant_plugin.handler, "_get_llm_response", new=AsyncMock(side_effect=[(first, None), (final, None)])
    ),
    patch.object(assistant_plugin.handler.tool_handler, "execute_tool_call", new_callable=AsyncMock) as mcp,
  ):
    await assistant_plugin.handler._handle_llm_conversation(messages, [], update=mock_update, context=mock_context)
  mcp.assert_not_awaited()
  assert not json.loads(next(item for item in messages if item["role"] == "tool")["content"])["ok"]


@pytest.mark.asyncio
async def test_local_tool_iteration_limit_reports_outcome(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.notes import Plugin as NotesPlugin

  notes = NotesPlugin()
  notes.set_config(assistant_plugin.config)
  notes.initialize()
  notes.admin_ids = [mock_update.effective_user.id]
  assistant_plugin.set_plugins({"notes": notes})
  call = SimpleNamespace(
    id="add-call", function=SimpleNamespace(name="lotb_notes_add", arguments='{"text":"Buy coffee"}')
  )
  response = SimpleNamespace(content=None, tool_calls=[call])
  with patch.object(
    assistant_plugin.handler, "_get_llm_response", new=AsyncMock(return_value=(response, None))
  ) as model:
    result = await assistant_plugin.handler._handle_llm_conversation([], [], update=mock_update, context=mock_context)
  assert model.await_count == 3
  assert "Note added successfully" in result
  assert "max tool call" not in result


@pytest.mark.asyncio
async def test_mcp_local_name_collision(assistant_plugin, mock_update):
  assistant_plugin.handler.tools = [{"type": "function", "function": {"name": "lotb_image_send"}}]
  with pytest.raises(ValueError, match="reserved"):
    await assistant_plugin.handler._available_tools(mock_update)


@pytest.mark.asyncio
async def test_mixed_tool_failure_preserves_local_outcome(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins.notes import Plugin as NotesPlugin

  notes = NotesPlugin()
  notes.set_config(assistant_plugin.config)
  notes.initialize()
  notes.admin_ids = [mock_update.effective_user.id]
  assistant_plugin.set_plugins({"notes": notes})
  local_call = SimpleNamespace(
    id="local", function=SimpleNamespace(name="lotb_notes_add", arguments='{"text":"Buy coffee"}')
  )
  mcp_call = SimpleNamespace(id="remote", function=SimpleNamespace(name="calendar_tool", arguments="{}"))
  response = SimpleNamespace(content=None, tool_calls=[local_call, mcp_call])
  with (
    patch.object(assistant_plugin.handler, "_get_llm_response", new=AsyncMock(return_value=(response, None))),
    patch.object(
      assistant_plugin.handler.tool_handler, "execute_tool_call", new=AsyncMock(return_value="failed")
    ) as remote,
  ):
    result = await assistant_plugin.handler._handle_llm_conversation([], [], update=mock_update, context=mock_context)
  assert "Note added successfully" in result
  assert "failed" in result
  assert notes.db_cursor.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 1
  assert remote.call_args.args[0].id == "remote"


@pytest.mark.asyncio
async def test_private_mcp_tool_cannot_be_called_by_name_in_a_group(assistant_plugin, mock_update, mock_context):
  handler = assistant_plugin.handler
  server = handler.mcp.servers[0]
  server["assistant_tools"] = ["get_avengers_roster"]
  handler.mcp.tool_to_server_map["get_avengers_roster"] = server
  handler.tools = [{"type": "function", "function": {"name": "get_avengers_roster"}}]
  mock_update.effective_chat.type = "group"
  assert await handler._available_tools(mock_update) == []

  call = MagicMock(id="private-call")
  call.function.name = "get_avengers_roster"
  model_call = MagicMock(content="", tool_calls=[call])
  final = MagicMock(content="Denied", tool_calls=[])
  with (
    patch.object(handler, "_get_llm_response", new=AsyncMock(side_effect=[(model_call, None), (final, None)])),
    patch.object(handler.tool_handler, "execute_tool_call", new_callable=AsyncMock) as dispatch,
  ):
    messages = [{"role": "user", "content": "Show me the Avengers roster"}]
    await handler._handle_llm_conversation(messages, [], update=mock_update, context=mock_context)
  dispatch.assert_not_awaited()
  assert messages[-1]["content"] == "Tool requires a private chat."

  mock_update.effective_chat.type = "private"
  assert await handler._available_tools(mock_update) == handler.tools


@pytest.mark.asyncio
async def test_private_assistant_remembers_after_transcript_eviction(assistant_plugin, mock_update, mock_context):
  from types import SimpleNamespace

  from lotb.plugins._llm.memory_jobs import MemoryJobs

  handler = assistant_plugin.handler
  handler.config.memory_enabled = True
  handler.config.mcp_servers = []
  handler.history.max_history = 2
  handler.initialize()
  assert handler.memory is not None
  worker = MemoryJobs(handler.memory, assistant_plugin, handler.config)
  mock_update.effective_chat.type = "private"
  mock_update.message.message_id = 1
  statement = "The Juventus derby starts at nine AM"
  extracted = json.dumps(
    [
      {
        "subject": "Juventus derby",
        "relation": "starts at",
        "target": "nine AM",
        "evidence": statement,
        "correction": False,
      }
    ]
  )
  response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=extracted))])
  with (
    patch.object(handler, "_handle_llm_conversation", new=AsyncMock(return_value="OK")) as conversation,
    patch.object(assistant_plugin, "llm_completion", new=AsyncMock(return_value=response)),
    patch.object(assistant_plugin, "send_typing_action", new_callable=AsyncMock),
  ):
    await handler.process_query(mock_update, mock_context, statement)
    mock_update.message.message_id = 2
    await handler.process_query(mock_update, mock_context, "Tell me a joke about Hulk")
    assert statement not in str(
      handler.history.get_conversation_history(mock_update.effective_user.id, mock_update.effective_chat.id)
    )
    await worker.extract()
    mock_update.message.message_id = 3
    await handler.process_query(mock_update, mock_context, "When does the Juventus derby start?")
    assert "Juventus derby starts at nine AM" in conversation.call_args.args[0][-1]["content"]

    mock_update.effective_chat.type = "group"
    mock_update.effective_chat.id += 1
    await handler.process_query(mock_update, mock_context, "When does the Juventus derby start?")
    assert "nine AM" not in conversation.call_args.args[0][-1]["content"]


def test_assistant_memory_job_registration_is_idempotent(assistant_plugin):
  from telegram.ext import JobQueue

  from lotb.plugins._llm.memory_jobs import MemoryJobs

  handler = assistant_plugin.handler
  handler.config.memory_enabled = True
  handler.initialize()
  assistant_plugin.memory_jobs = MemoryJobs(handler.memory, assistant_plugin, handler.config)
  queue = JobQueue()
  assistant_plugin.set_job_queue(queue)
  assistant_plugin.set_job_queue(queue)
  assert {job.name for job in queue.jobs()} == {"llm_memory_extract", "llm_memory_maintain"}
  assert len(queue.jobs()) == 2
  assert all(job.callback.__self__ is assistant_plugin for job in queue.jobs())


@pytest.mark.asyncio
@pytest.mark.parametrize("fixture_name", ["simple_plugin", "assistant_plugin"])
@pytest.mark.parametrize(
  ("chat_type", "enabled", "listed", "allowed"),
  [
    ("private", False, False, True),
    ("group", False, True, False),
    ("group", True, False, False),
    ("group", True, True, True),
    ("supergroup", True, True, True),
  ],
)
async def test_llm_passes_quoted_photo_and_caption(
  fixture_name, chat_type, enabled, listed, allowed, request, mock_update, mock_context
):
  from telegram import PhotoSize

  plugin = request.getfixturevalue(fixture_name)
  mock_update.effective_chat.type = chat_type
  plugin.auth_group_enabled = enabled
  plugin.auth_group_ids = [mock_update.effective_chat.id] if listed else []
  mock_update.message.text = "/llm What is this?"
  mock_update.message.reply_to_message = MagicMock()
  quoted = mock_update.message.reply_to_message
  quoted.text = None
  quoted.caption = "Seen outside the Juventus stadium"
  quoted.photo = (PhotoSize("small", "s", 90, 90), PhotoSize("large", "l", 640, 640))
  photo_file = MagicMock()
  photo_file.file_size = 3
  photo_file.download_as_bytearray = AsyncMock(return_value=bytearray(b"\xff\xd8\xff"))
  mock_context.bot.get_file = AsyncMock(return_value=photo_file)
  response = MagicMock()
  response.choices[0].message.content = "A Juventus scarf"
  response.choices[0].message.tool_calls = []
  with (
    patch.object(plugin, "llm_completion", new=AsyncMock(return_value=response)) as completion,
    patch.object(plugin, "send_typing_action", new_callable=AsyncMock),
  ):
    if fixture_name == "assistant_plugin":
      plugin.handler.tools = []
    await plugin.execute(mock_update, mock_context)

  if not allowed:
    mock_context.bot.get_file.assert_not_awaited()
    completion.assert_not_awaited()
    assert "Quoted photos require" in mock_update.message.reply_text.call_args.args[0]
    return

  mock_context.bot.get_file.assert_awaited_once_with("large")
  assert completion.call_args.kwargs["messages"][-1]["content"] == [
    {"type": "text", "text": "What is this?\n\nQuoted message:\nSeen outside the Juventus stadium"},
    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9j/"}},
  ]
  scope = (mock_update.effective_user.id, mock_update.effective_chat.id)
  assert plugin.handler.history.get_conversation_history(*scope)[0]["content"] == "What is this?"


@pytest.mark.asyncio
async def test_mcp_discovery_connects_and_maps_tools_and_resources():
  from contextlib import asynccontextmanager
  from types import SimpleNamespace

  from lotb.plugins._llm.mcp_manager import MCPManager

  server = {"name": "avengers", "url": "https://avengers.example", "auth_value": "fake-token"}
  manager = MCPManager(MagicMock(), [server])
  tool = {"type": "function", "function": {"name": "get_avengers_roster"}}
  resource = SimpleNamespace(
    uri="avengers://roster", name="Avengers roster", description="Active Avengers", mimeType="text/plain"
  )
  session = MagicMock()
  session.initialize = AsyncMock()
  session.list_resources = AsyncMock(return_value=SimpleNamespace(resources=[resource]))
  http_client = MagicMock()
  read, write = object(), object()

  @asynccontextmanager
  async def managed(value):
    yield value

  path = "lotb.plugins._llm.mcp_manager"
  with (
    patch(f"{path}.create_mcp_http_client", side_effect=lambda **_: managed(http_client)) as client_factory,
    patch(f"{path}.streamable_http_client", side_effect=lambda **_: managed((read, write))) as transport,
    patch(f"{path}.ClientSession", side_effect=lambda *_: managed(session)) as session_factory,
    patch(f"{path}.load_mcp_tools", new=AsyncMock(return_value=[tool])) as load_tools,
  ):
    assert await manager.load_all_tools() == [tool]
    client_factory.assert_called_once_with(headers={"Authorization": "Bearer fake-token"})
    transport.assert_called_once_with(url="https://avengers.example/mcp", http_client=http_client)
    session_factory.assert_called_once_with(read, write)
    session.initialize.assert_awaited_once()
    load_tools.assert_awaited_once_with(session=session, format="openai")

    assert await manager.load_all_resources() == [
      {
        "uri": "avengers://roster",
        "name": "Avengers roster",
        "description": "Active Avengers",
        "mimeType": "text/plain",
      }
    ]

    session.initialize.side_effect = RuntimeError("Avengers Tower is offline")
    assert await manager.load_all_tools() == []
    load_tools.assert_awaited_once()

  assert manager.tool_to_server_map == {"get_avengers_roster": server}
  assert manager.resource_to_server_map == {"avengers://roster": server}


@pytest.mark.asyncio
@pytest.mark.parametrize(
  ("contents", "expected"),
  [
    (b"\x89PNG\r\n\x1a\n", "data:image/png;base64,"),
    (b"RIFF\x00\x00\x00\x00WEBP", "data:image/webp;base64,"),
    (b"SURPRISE", None),
  ],
)
async def test_quoted_photo_format(contents, expected, simple_plugin, mock_update, mock_context):
  from telegram import PhotoSize

  from lotb.plugins._llm.quoted_message import quoted_content

  mock_update.effective_chat.type = "private"
  mock_update.message.reply_to_message = MagicMock(text=None, caption=None, photo=(PhotoSize("pic", "p", 24, 24),))
  photo_file = MagicMock(file_size=len(contents), download_as_bytearray=AsyncMock(return_value=bytearray(contents)))
  mock_context.bot.get_file = AsyncMock(return_value=photo_file)
  if expected is None:
    with pytest.raises(ValueError, match="unsupported image format"):
      await quoted_content("What's that?", mock_update, mock_context.bot, simple_plugin)
  else:
    parts = await quoted_content("What's that?", mock_update, mock_context.bot, simple_plugin)
    assert parts[1]["image_url"]["url"].startswith(expected)


@pytest.mark.asyncio
@pytest.mark.parametrize(
  ("stage", "error"),
  [
    ("photo", "exceeds the 10 MiB limit"),
    ("file", "exceeds the 10 MiB limit"),
    ("download", "exceeds the 10 MiB limit"),
    ("telegram", "Could not download the quoted photo"),
  ],
)
async def test_quoted_photo_rejects_failed_downloads(stage, error, simple_plugin, mock_update, mock_context):
  from telegram import PhotoSize
  from telegram.error import BadRequest

  from lotb.plugins._llm import quoted_message

  mock_update.effective_chat.type = "private"
  mock_update.message.reply_to_message = MagicMock(
    text=None, caption=None, photo=(PhotoSize("big", "b", 128, 128, 5 if stage == "photo" else None),)
  )
  download = AsyncMock(return_value=bytearray(b"12345"))
  file = MagicMock(file_size=5 if stage == "file" else None, download_as_bytearray=download)
  mock_context.bot.get_file = AsyncMock(return_value=file)
  if stage == "telegram":
    download.side_effect = BadRequest("The Juventus photo vanished")
  with (
    patch.object(quoted_message, "MAX_PHOTO_BYTES", 4),
    pytest.raises(ValueError, match=error),
  ):
    await quoted_message.quoted_content("What's that?", mock_update, mock_context.bot, simple_plugin)
  if stage == "photo":
    mock_context.bot.get_file.assert_not_awaited()
  if stage in ("photo", "file"):
    download.assert_not_awaited()


@pytest.mark.asyncio
async def test_memory_worker_retries_a_missing_model_response(assistant_plugin, request):
  import sqlite3
  from types import SimpleNamespace

  from lotb.plugins._llm.memory import MemoryStore
  from lotb.plugins._llm.memory_jobs import MemoryJobs

  store = MemoryStore(sqlite3.connect(":memory:"))
  request.addfinalizer(store.db.close)
  worker = MemoryJobs(store, assistant_plugin, assistant_plugin.config_handler)
  store.enqueue((17, 7), 12, "I watch Juventus matches with Alex.")
  response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None))])
  with patch.object(assistant_plugin, "llm_completion", new=AsyncMock(return_value=response)) as completion:
    await worker.extract()
    completion.assert_awaited_once()
  assert store.recall((17, 7), "Juventus") == []
  assert store.claim() is None

  with store.db:
    store.db.execute("UPDATE assistant_memory_jobs SET available_at = 0")
  job = store.claim()
  assert job is not None
  assert job.attempt == 2
  assert job.text == "I watch Juventus matches with Alex."
