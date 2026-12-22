"""
Agent — Realtime Recipe

High-level API for managing Agora Conversational AI Agents using a single
OpenAIRealtime MLLM on the V3 Platform API. The MLLM replaces the cascading
STT->LLM->TTS:

  OpenAIRealtime (voice-to-voice, server_vad turn detection)

OPENAI_API_KEY is REQUIRED for this recipe — validated in start(), not __init__.
"""
import logging
import os
from typing import Any, Dict

from agora_agent import AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from realtime_config import DEFAULT_REALTIME_MODEL, build_realtime_mllm

logger = logging.getLogger("uvicorn.error")

# Limits of the v3 API for RTC sessions.
MAX_CHANNEL_NAME_BYTES = 64
MAX_RTC_UID = 2147483647


def validate_session_args(channel_name: str, agent_uid: int, user_uid: int) -> None:
    """Reject values the v3 API would refuse before calling it."""
    if not channel_name or not str(channel_name).strip():
        raise ValueError("channel_name is required and cannot be empty")
    if len(str(channel_name).encode("utf-8")) > MAX_CHANNEL_NAME_BYTES:
        raise ValueError(f"channel_name must be at most {MAX_CHANNEL_NAME_BYTES} bytes")
    if agent_uid <= 0:
        raise ValueError("agent_uid is required and cannot be empty")
    if user_uid <= 0:
        raise ValueError("user_uid is required and cannot be empty")
    if agent_uid > MAX_RTC_UID or user_uid > MAX_RTC_UID:
        raise ValueError(f"agent_uid and user_uid must be at most {MAX_RTC_UID}")


class Agent:
    """
    High-level wrapper for an Agora Conversational AI Agent using OpenAI Realtime.

    Uses OpenAIRealtime MLLM (voice-to-voice, server_vad) attached via .with_mllm().
    No separate STT, LLM, or TTS vendors are used. OPENAI_API_KEY is required and
    is validated at start() time.
    """

    def __init__(self):
        self.app_id = os.getenv("AGORA_APP_ID")
        self.app_certificate = os.getenv("AGORA_APP_CERTIFICATE")
        self.greeting = os.getenv(
            "AGENT_GREETING",
            "Hi! I'm a realtime voice assistant — let's just talk.",
        )

        # OPENAI_API_KEY is required for OpenAI Realtime MLLM. Do NOT raise here —
        # validated at start() so the server still boots when the key is missing.
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.openai_model = os.getenv("OPENAI_MODEL", DEFAULT_REALTIME_MODEL)

        if not self.app_id or not self.app_certificate:
            raise ValueError("AGORA_APP_ID and AGORA_APP_CERTIFICATE are required")

        self.client = AsyncAgora(
            app_id=self.app_id,
            app_certificate=self.app_certificate,
        )

        # Track active sessions by session ID
        self._sessions: Dict[str, Any] = {}

    def configuration(self) -> AgoraAgent:
        # The OpenAI Realtime key is always bring-your-own (V3 credential mode byok).
        mllm = build_realtime_mllm(self.openai_api_key, self.openai_model)
        return AgoraAgent(client=self.client, greeting=self.greeting).with_mllm(mllm)

    async def start(
        self,
        channel_name: str,
        agent_uid: int,
        user_uid: int,
    ) -> Dict[str, Any]:
        """Start realtime voice agent."""
        validate_session_args(channel_name, agent_uid, user_uid)

        # Validate OPENAI_API_KEY at start time (not __init__) so the server boots
        # even when the key is absent, but refuses to start an agent without it.
        if not self.openai_api_key:
            raise ValueError(
                "OPENAI_API_KEY is required for the realtime MLLM recipe "
                "(set it in server/.env.local)"
            )

        session = self.configuration().create_async_session(
            channel=channel_name,
            agent_uid=str(agent_uid),
            remote_uids=[str(user_uid)],
            idle_timeout=30,
            max_duration=3600,  # hard stop after one hour (seconds)
            audio_scenario="chorus",  # web client → ultra-low-latency chorus profile
        )

        logger.info(
            "Starting realtime agent channel=%s agent_uid=%s user_uid=%s model=%s",
            channel_name,
            agent_uid,
            user_uid,
            self.openai_model,
        )

        try:
            # start() returns the session ID, which /stopAgent needs.
            agent_id = await session.start()
        except Exception:
            logger.exception(
                "Failed to start realtime agent channel=%s agent_uid=%s user_uid=%s",
                channel_name,
                agent_uid,
                user_uid,
            )
            raise

        # Save session for later stop
        self._sessions[agent_id] = session

        logger.info(
            "Started realtime agent agent_id=%s channel=%s",
            agent_id,
            channel_name,
        )

        return {
            "agent_id": agent_id,
            "channel_name": channel_name,
            "status": "started",
        }

    async def stop(self, agent_id: str) -> None:
        """Stop a session. Succeeds if it has already ended or is already stopping."""
        if not agent_id or not str(agent_id).strip():
            raise ValueError("agent_id is required and cannot be empty")

        session = self._sessions.pop(agent_id, None)
        try:
            if session:
                await session.stop()
            else:
                # Not started by this process, for example after a restart.
                await self.client.stop_agent(agent_id)
        except Exception:
            # The agent may still be running. Keep the session so the caller can retry.
            if session:
                self._sessions[agent_id] = session
            logger.exception("Failed to stop agent agent_id=%s", agent_id)
            raise

        logger.info("Stopped agent agent_id=%s", agent_id)
