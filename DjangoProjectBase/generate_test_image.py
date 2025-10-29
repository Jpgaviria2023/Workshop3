# generate_test_image.py
import os
from dotenv import load_dotenv

load_dotenv('openAI.env')
api_key = os.getenv('openai_apikey') or os.getenv('OPENAI_API_KEY')
print("API key present:", bool(api_key))

try:
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        use_new = True
    except Exception:
        import openai
        openai.api_key = api_key
        client = openai
        use_new = False

    if not api_key:
        raise RuntimeError("No API key found")

    if use_new:
        # tamaño válido
        resp = client.images.generate(model="gpt-image-1", prompt="a small red ball", n=1, size="1024x1024")
        print("Response OK (new SDK).")
        # intenta mostrar si viene url o b64
        d0 = resp.data[0]
        print("Has url?:", bool(getattr(d0, "url", None)))
        print("Has b64_json?:", bool(getattr(d0, "b64_json", None)))
    else:
        resp = client.Image.create(prompt="a small red ball", n=1, size="1024x1024", n=1)
        print("Response OK (old SDK).")
        print("Response keys:", list(resp.keys()) if isinstance(resp, dict) else type(resp))
except Exception as e:
    print("Test call failed:", type(e).__name__, str(e))

