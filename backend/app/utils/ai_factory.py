from typing import Any

from agno.agent import Agent
from agno.models.anthropic.claude import Claude
from agno.models.google.gemini import Gemini
from agno.models.openai.like import OpenAILike
from agno.models.openai.responses import OpenAIResponses
from agno.team import Team

from app.config.setting import settings


class AgnoFactory:
    """Agno 工厂类 - 统一管理 Agent、Team 创建逻辑"""

    # 配置常量
    AGENT_DESCRIPTION = "你是一个有用的AI助手，可以帮助用户回答问题和提供帮助。"
    AGENT_INSTRUCTIONS = ["保持回答简洁明了", "如果不确定，请说明"]
    AGENT_EXPECTED_OUTPUT = "中文回答"
    AGENT_TEMPERATURE = 0.7
    NUM_HISTORY_RUNS = 3
    REQUEST_TIMEOUT = 60.0  # LLM 请求总超时（秒），流式响应需放长
    CONNECT_TIMEOUT = 10.0  # TCP 连接超时（秒）

    # 支持的消息格式（与 AiModelConfigSchema.message_format 保持一致）| Supported message formats
    MESSAGE_FORMATS = ("openai_chat", "openai_responses", "anthropic", "gemini")

    def build_model(self, model_config: dict[str, Any] | None) -> Any:
        """按消息格式构造 agno 模型实例。

        参数:
        - model_config (dict | None): 模型配置，含 base_url/api_key/model_id/temperature/message_format。

        返回:
        - Any: agno 模型实例（OpenAILike / OpenAIResponses / Claude / Gemini）。

        流程 / Logic: 按 message_format 选模型类；未知值回退 openai_chat，避免历史脏数据导致服务不可用。
        """
        config = model_config or {}
        base_url = config.get("base_url") or settings.OPENAI_BASE_URL
        api_key = config.get("api_key") or settings.OPENAI_API_KEY
        model_id = config.get("model_id") or settings.OPENAI_MODEL
        temperature = config.get("temperature")
        if not isinstance(temperature, (int, float)):
            temperature = self.AGENT_TEMPERATURE
        message_format = config.get("message_format") or "openai_chat"
        if message_format not in self.MESSAGE_FORMATS:
            message_format = "openai_chat"

        if message_format == "openai_responses":
            return OpenAIResponses(id=model_id, api_key=api_key, base_url=base_url, temperature=temperature, timeout=self.REQUEST_TIMEOUT)
        if message_format == "anthropic":
            # Anthropic SDK 无独立 base_url 参数，经 client_params 透传自定义网关端点
            return Claude(
                id=model_id,
                api_key=api_key,
                temperature=temperature,
                timeout=self.REQUEST_TIMEOUT,
                client_params={"base_url": base_url},
            )
        if message_format == "gemini":
            # Gemini SDK 的自定义端点在 http_options.base_url 中透传
            return Gemini(
                id=model_id,
                api_key=api_key,
                temperature=temperature,
                client_params={"http_options": {"base_url": base_url}},
            )
        return OpenAILike(id=model_id, api_key=api_key, base_url=base_url, temperature=temperature, timeout=self.REQUEST_TIMEOUT)

    def create_agent(
        self,
        user_id: str,
        team_id: str,
        session_id: str,
        db: Any | None = None,
        model_config: dict[str, Any] | None = None,
        tools: list[Any] | None = None,
    ) -> Team:
        """创建带 Agent 的 Team 实例。

        参数:
        - user_id (str): 用户标识。
        - team_id (str): 团队标识。
        - session_id (str): 会话 ID。
        - db (Any | None): Agno 持久化数据库实例，可选。
        - model_config (dict | None): 运行时模型配置，覆盖系统默认。
            支持字段：base_url, api_key, model_id, temperature, message_format。
        - tools (list[Any] | None): 需要注入给 Agent 的工具（**只读工具**，由调用方按开关决定）。

        返回:
        - Team: 配置好的 Team。
        """
        model = self.build_model(model_config)

        # 创建 Agent
        fasttrade_agent = Agent(
            id=user_id,
            name="fasttrade_agent",
            role="You are a helpful AI assistant",
            description=self.AGENT_DESCRIPTION,
            tools=list(tools or []),
        )

        # 创建 Team
        fasttrade_team = Team(
            id=team_id,
            user_id=user_id,
            session_id=session_id,
            model=model,
            members=[fasttrade_agent],
            instructions=self.AGENT_INSTRUCTIONS,
            expected_output=self.AGENT_EXPECTED_OUTPUT,
            add_datetime_to_context=True,
            add_history_to_context=True,
            markdown=True,
            num_history_runs=self.NUM_HISTORY_RUNS,
            input_schema=None,
            output_schema=None,
            parse_response=True,
            read_chat_history=True,
            db=db,
        )

        return fasttrade_team
