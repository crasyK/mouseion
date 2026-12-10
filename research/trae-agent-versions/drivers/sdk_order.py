"""Send one Responses and one Chat Completions request with Trae's exact keyword arguments through the installed
OpenAI SDK to a local recording stub (argv: PORT). Prints nothing; the stub records the bytes."""
import sys, openai
port = int(sys.argv[1])
c = openai.OpenAI(api_key="sk-DUMMY-KEY", base_url=f"http://127.0.0.1:{port}/v1", max_retries=0)
tools_r = [{"name": "t", "description": "d", "parameters": {"type": "object", "properties": {}}, "strict": True, "type": "function"}]
try:
    c.responses.create(input=[{"role": "user", "content": "hi ü"}], model="m", tools=tools_r, temperature=0.7,
                       top_p=0.95, max_output_tokens=16384)
except Exception as e:
    pass
tools_c = [{"function": {"name": "t", "description": "d", "parameters": {"type": "object", "properties": {}}}, "type": "function"}]
try:
    c.chat.completions.create(model="m", messages=[{"content": "hi ü", "role": "user"}], tools=tools_c, temperature=0.7,
                              top_p=0.95, extra_headers=None, n=1, max_tokens=16384)
except Exception as e:
    pass
