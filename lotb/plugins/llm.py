from telegram import Update
from telegram.ext import ContextTypes
from telegram.ext import JobQueue

from lotb.common.plugin_class import PluginBase
from lotb.plugins._llm.assistant import AssistantHandler
from lotb.plugins._llm.config import LLMConfig
from lotb.plugins._llm.memory_jobs import MemoryJobs
from lotb.plugins._llm.simple import SimpleLLMHandler


class Plugin(PluginBase):
  def __init__(self) -> None:
    super().__init__(
      name="llm",
      description="Chat llm assistant, ask anything with /llm <query>, supports simple and assistant mode",
      require_auth=False,
    )
    self.memory_jobs: MemoryJobs | None = None
    self.handler: AssistantHandler | SimpleLLMHandler | None = None
    self.config_handler: LLMConfig | None = None

  def initialize(self):
    self.initialize_plugin()

    if not hasattr(self, "config") or self.config is None:
      self.log_error("Configuration not loaded")
      return

    self.config_handler = LLMConfig(self.config)

    warnings = self.config_handler.validate()
    for warning in warnings:
      self.log_warning(warning)

    if self.config_handler.assistant_mode:
      self.handler = AssistantHandler(self, self.config_handler)
      self.log_info("LLM plugin running in assistant mode (MCP enabled)")
    else:
      self.handler = SimpleLLMHandler(self, self.config_handler)
      self.log_info("LLM plugin running in simple mode")

    self.handler.initialize()
    if isinstance(self.handler, AssistantHandler) and self.handler.memory:
      self.memory_jobs = MemoryJobs(self.handler.memory, self, self.config_handler)
    self.log_info(self.config_handler.get_info())

  def set_job_queue(self, job_queue: JobQueue | None):
    if job_queue is None or self.memory_jobs is None:
      return
    for name, callback, interval in (
      ("llm_memory_extract", self.extract_memory, 120),
      ("llm_memory_maintain", self.maintain_memory, 86400),
    ):
      if not job_queue.get_jobs_by_name(name):
        job_queue.run_repeating(callback, interval=interval, name=name)

  async def extract_memory(self, context: ContextTypes.DEFAULT_TYPE):
    if self.memory_jobs:
      await self.memory_jobs.extract()

  async def maintain_memory(self, context: ContextTypes.DEFAULT_TYPE):
    if self.memory_jobs:
      await self.memory_jobs.maintain()

  async def execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    if self.handler:
      await self.handler.execute(update, context)
    else:
      self.log_error("Handler not initialized")
      if update.effective_chat:
        await update.effective_chat.send_message("Plugin not properly initialized")
