"""A local model on Mac as an agent, through MLX. The default is Gemma 4.

The model runs on the Apple GPU with mlx-lm. It needs no API key and no
internet connection after the first download.

mlx-lm takes text only, so the agent writes the tool definitions into the
system prompt, and the model answers with one tool call as JSON. Gemma writes
its reasoning first, between <|channel>thought and <channel|>. The agent keeps
the full text in self.trace and reads only the answer after the reasoning.

To test a model after training with MLX, give the adapter folder:
    --arg adapter_path=out/my_adapter
"""
from __future__ import annotations

from typing import Optional

from ..agent import ToolCall, ToolResult
from . import text_tool_calls

MODEL = "mlx-community/gemma-4-e2b-it-4bit"
THINK_END = "<channel|>"


class MLXAgent:
    def __init__(self, model: str = MODEL, adapter_path: Optional[str] = None,
                 temperature: float = 0.0, max_tokens: int = 1024):
        """
        model:        a model from the mlx-community organisation on Hugging Face.
        adapter_path: a folder with LoRA weights to load on top of the model.
        temperature:  0 gives the most likely answer, so that two exams give the same result.
        max_tokens:   the maximum length of one answer, reasoning included.
        """
        from mlx_lm import load
        from mlx_lm.sample_utils import make_sampler

        self.model = model
        self.name = model.split("/")[-1].lower().replace("-", "_") + ("_adapter" if adapter_path else "")
        self.llm, self.tokenizer = load(model, adapter_path=adapter_path)
        self.sampler = make_sampler(temp=float(temperature))
        self.max_tokens = int(max_tokens)
        self.input_tokens = 0
        self.output_tokens = 0

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        self.messages = [{"role": "system", "content": text_tool_calls.system_prompt(rulebook, tools)},
                         {"role": "user", "content": text_tool_calls.first_message(ticket)}]
        self.trace = []    # (prompt, full output with the reasoning) for each step

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        from mlx_lm import generate

        if last is not None:
            self.messages.append({"role": "user", "content": text_tool_calls.result_message(last)})
        prompt = self.tokenizer.apply_chat_template(self.messages, add_generation_prompt=True, tokenize=False)
        text = generate(self.llm, self.tokenizer, prompt=prompt, max_tokens=self.max_tokens,
                        sampler=self.sampler)
        self.trace.append((prompt, text))
        self.input_tokens += len(self.tokenizer.encode(prompt))
        self.output_tokens += len(self.tokenizer.encode(text))
        answer = text.split(THINK_END)[-1].strip()
        self.messages.append({"role": "assistant", "content": answer})
        return text_tool_calls.parse(answer)
