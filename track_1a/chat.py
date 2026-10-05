import os
import sys
from openai import OpenAI

# Windows terminalinde Türkçe karakter sorununu çözer
sys.stdout.reconfigure(encoding="utf-8")

api_key = os.getenv("CSCS_INFERENCE_API_KEY")
if not api_key:
    print(
        "HATA: CSCS_INFERENCE_API_KEY bulunamadı. PowerShell'de ortam değişkenini tanımlayın."
    )
    sys.exit(1)

client = OpenAI(
    base_url="https://api.inference.cscs.ch/v1",
    api_key=api_key,
)

MODEL = "swiss-ai/Apertus-v1.5-8B"

print(f"--- Apertus Test Konsolu ({MODEL}) ---")
print("Çıkmak için 'q' veya 'exit' yazıp Enter'a bas.\n")

while True:
    try:
        user_prompt = input("Sen: ")
        if user_prompt.strip().lower() in ["exit", "q", "quit"]:
            print("Görüşmek üzere!")
            break

        if not user_prompt.strip():
            continue

        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": user_prompt}],
            temperature=0.2,
        )

        reply = response.choices[0].message.content
        print(f"\nApertus: {reply}\n{'-'*40}\n")

    except KeyboardInterrupt:
        print("\nÇıkış yapıldı.")
        break
    except Exception as e:
        print(f"\nHata oluştu: {e}\n")