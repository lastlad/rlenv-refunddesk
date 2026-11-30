"""A model on Thinking Machines' Tinker service as an agent, for example Inkling-2-Mini.

The model runs on Tinker. This program only builds the prompts and reads the
answers. The Tinker Cookbook renderer for the model does both: it gives the
MCP tool definitions to the model as real tools, and it reads the model's tool
call back from the sampled tokens.

The agent needs TINKER_API_KEY.

To test a model that you trained on Tinker, give the checkpoint path:
    --arg model_path=tinker://...
"""
from __future__ import annotations

import inspect
import json
import os
from typing import Optional

from ..agent import ToolCall, ToolResult

MODEL = "thinkingmachines/Inkling-2-Mini"


class TinkerAgent:
    def __init__(self, model: str = MODEL, model_path: Optional[str] = None, effort: float = 0.3,
                 max_tokens: int = 4096, temperature: float = 0.0, renderer: Optional[str] = None,
                 sampler=None):
        """
        model:       the base model on Tinker. It also selects the renderer and the tokenizer.
        model_path:  a tinker:// path to trained weights, instead of the base model.
        effort:      Inkling's thinking effort, from 0 to 1. More effort uses more tokens.
                     Only renderers with an effort setting use it, for example Inkling.
        temperature: 0 gives the most likely answer, so that two exams give similar results.
        renderer:    the Tinker Cookbook renderer. The default is the recommended renderer
                     for the model. For example, Qwen3 has "qwen3" (with thinking) and
                     "qwen3_disable_thinking".
        sampler:     a sampling client to use instead of Tinker; the tests give a fake one.
        """
        if sampler is None and not os.environ.get("TINKER_API_KEY"):
            raise RuntimeError("TINKER_API_KEY is not set. Paste your key into the .env file.")
        import tinker
        from tinker_cookbook import model_info, renderers
        from tinker_cookbook.tokenizer_utils import get_tokenizer

        self.model = model_path or model
        self.name = (model_path.rstrip("/").split("/")[-1] if model_path else model.split("/")[-1]).lower().replace("-", "_")
        renderer = renderer or model_info.get_recommended_renderer_names(model)[0]
        self.renderer = renderers.get_renderer(renderer, get_tokenizer(model), model_name=model)
        if sampler is None:
            client = tinker.ServiceClient().create_sampling_client(model_path=model_path,
                                                                    base_model=None if model_path else model)
            sampler = client.result() if callable(getattr(client, "result", None)) else client
        self.sampler = sampler
        self.effort = float(effort)
        accepts_effort = "effort" in inspect.signature(self.renderer.build_generation_prompt).parameters
        self.prompt_settings = {"effort": self.effort} if accepts_effort else {}
        self.sampling_params = tinker.SamplingParams(max_tokens=int(max_tokens), temperature=float(temperature),
                                                     stop=self.renderer.get_stop_sequences())
        self.input_tokens = 0
        self.output_tokens = 0

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        specs = [{"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}
                 for t in tools]
        self.messages = self.renderer.create_conversation_prefix_with_tools(specs, rulebook)
        self.messages.append({"role": "user",
                              "content": f"Ticket from customer {ticket['customer']}: {ticket['message']}"})
        self.pending = []      # more tool calls from one answer, sent one per step
        self.call_id = None

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        if last is not None:
            content = f"Error: {last.error}" if last.error else json.dumps(last.data)
            result = {"role": "tool", "name": last.tool, "content": content}
            if self.call_id:
                result["tool_call_id"] = self.call_id
            self.messages.append(result)
        if not self.pending:
            self.pending = self._sample()
            if not self.pending:
                return None
        call_id, call = self.pending.pop(0)
        self.call_id = call_id
        return call

    def _sample(self) -> list:
        prompt = self.renderer.build_generation_prompt(self.messages, **self.prompt_settings)
        response = self.sampler.sample(prompt, num_samples=1, sampling_params=self.sampling_params).result()
        tokens = response.sequences[0].tokens
        self.input_tokens += prompt.length
        self.output_tokens += len(tokens)
        message, _ = self.renderer.parse_response(tokens)
        self.messages.append(message)
        calls = []
        for tool_call in message.get("tool_calls", []):
            try:
                arguments = json.loads(tool_call.function.arguments or "{}")
            except ValueError:
                arguments = None
            if isinstance(arguments, dict):
                calls.append((tool_call.id, ToolCall(tool_call.function.name, arguments)))
        return calls
