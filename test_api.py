from dotenv import load_dotenv
import anthropic

load_dotenv(override=True)
client = anthropic.Anthropic()

resp = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=1000,
    messages=[{"role": "user", "content": "Di 'API operativa' en una frase de master de D&D."}],
)

texto = "".join(b.text for b in resp.content if b.type == "text")
print(texto)