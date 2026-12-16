import os
import time

from dotenv import load_dotenv
from groq import APIStatusError, Groq, RateLimitError

MAX_ATTEMPTS = 4
BASE_DELAY_S = 2.0


def _create_completion(client, model, messages, json_mode):
    kwargs = {
        "model": model,
        "messages": messages,
        "temperature": 0,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        return client.chat.completions.create(**kwargs)
    except APIStatusError as exc:
        if json_mode and exc.status_code == 400:
            kwargs.pop("response_format", None)
            return client.chat.completions.create(**kwargs)
        raise


def complete(system, user, json_mode=False):
    """Call Groq chat completions and return text plus token counts."""
    load_dotenv()
    api_key = os.environ.get("GROQ_API_KEY")
    model = os.environ.get("MODEL")
    if not api_key or not model:
        raise RuntimeError(
            "GROQ_API_KEY and MODEL must be set in the environment or .env file"
        )

    client = Groq(api_key=api_key, max_retries=0)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    try:
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = _create_completion(client, model, messages, json_mode)
                break
            except (RateLimitError, APIStatusError) as exc:
                status = getattr(exc, "status_code", None)
                if status not in (429, 503) or attempt == MAX_ATTEMPTS - 1:
                    raise
                time.sleep(BASE_DELAY_S * (2 ** attempt))
    finally:
        client.close()

    text = response.choices[0].message.content or ""
    usage = response.usage
    tokens_in = usage.prompt_tokens if usage else 0
    tokens_out = usage.completion_tokens if usage else 0
    return {"text": text, "tokens_in": tokens_in, "tokens_out": tokens_out}
