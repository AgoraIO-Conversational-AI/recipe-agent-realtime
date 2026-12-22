"""Build the OpenAIRealtime MLLM vendor for the realtime recipe.

The MLLM replaces the cascading STT->LLM->TTS. Turn detection is MLLM-owned
(`server_vad`); on the V3 API it is sent as the realtime pipeline's
`turn_detection`. The greeting is set on the agent, not on the MLLM.
"""
from typing import List, Optional

from agora_agent.agentkit.vendors import OpenAIRealtime

DEFAULT_REALTIME_MODEL = "gpt-realtime"
REALTIME_TURN_DETECTION = {"type": "server_vad"}


def build_realtime_mllm(
    api_key: str,
    model: str = DEFAULT_REALTIME_MODEL,
    input_modalities: Optional[List[str]] = None,
) -> OpenAIRealtime:
    kwargs = {
        "api_key": api_key,
        "model": model,
        "turn_detection": dict(REALTIME_TURN_DETECTION),
    }
    if input_modalities:
        kwargs["input_modalities"] = input_modalities
    return OpenAIRealtime(**kwargs)
