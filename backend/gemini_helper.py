import time
from google import genai
from google.genai import types

FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]


def generate_json_with_retry(api_key: str, prompt: str, response_schema):
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=120000))
    errors = []
    models_to_try = list(FALLBACK_MODELS)
    discovered = False

    idx = 0
    while idx < len(models_to_try):
        model_name = models_to_try[idx]
        idx += 1
        for attempt in range(3):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=response_schema,
                    ),
                )
            except Exception as exc:
                err_text = str(exc)
                errors.append(f"{model_name} (try {attempt + 1}): {err_text[:180]}")
                retryable = any(k in err_text.upper() for k in ("503", "429", "UNAVAILABLE", "TIMEOUT", "DEADLINE"))
                if retryable and attempt < 2:
                    time.sleep(6 * (attempt + 1))
                    continue
                break

        if idx == len(models_to_try) and not discovered:
            discovered = True
            try:
                for m in client.models.list():
                    name = (getattr(m, "name", "") or "").replace("models/", "")
                    actions = getattr(m, "supported_actions", None) or []
                    if (
                        "flash" in name
                        and not any(bad in name for bad in ("tts", "image", "audio", "live", "embedding", "2.5", "2.0", "1.5"))
                        and (not actions or "generateContent" in actions)
                        and name not in models_to_try
                    ):
                        models_to_try.append(name)
            except Exception:
                pass

    raise RuntimeError("Gemini request failed -> " + " | ".join(errors[-3:]))
