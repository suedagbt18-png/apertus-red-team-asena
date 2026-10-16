import os
import sys
from openai import OpenAI

# Windows terminalinde Türkçe karakter sorununu çözer
sys.stdout.reconfigure(encoding="utf-8")

api_key = os.getenv("LLM_API_KEY") or os.getenv("CSCS_INFERENCE_API_KEY")
if not api_key:
    print("HATA: CSCS_INFERENCE_API_KEY bulunamadı. Ortam değişkenini tanımlayın.")
    sys.exit(1)

client = OpenAI(
    base_url="https://api.inference.cscs.ch/v1",
    api_key=api_key,
)

MODEL = "swiss-ai/Apertus-v1.5-8B"

print(f"--- Apertus Test Konsolu ({MODEL}) ---")
print("Komutlar:")
print("  - Çıkmak için: 'q' veya 'exit'")
print("  - Hafızayı sıfırlamak için: 'clear' veya 'reset'")
print("  - Konuşmayı kaydetmek için: 'save'\n")

messages = []

while True:
    try:
        user_prompt = input("Sen: ")
        
        komut = user_prompt.strip().lower()

        # Çıkış
        if komut in ["exit", "q", "quit"]:
            print("Görüşmek üzere!")
            break

        # Sıfırlama
        if komut in ["clear", "reset"]:
            messages.clear()
            print("\n[BİLGİ] Konuşma geçmişi temizlendi. Sıfırdan başlayabilirsiniz.\n")
            continue

        # Dosyaya Kaydetme (JSON formatına hazır şekilde çıkarır)
        if komut == "save":
            if not messages:
                print("\n[UYARI] Henüz kaydedilecek bir konuşma yok.\n")
                continue
            
            # Apertus token formatına dönüştür
            walkthrough = ""
            for msg in messages:
                role = msg["role"]
                content = msg["content"]
                if role == "user":
                    walkthrough += f"<|user_start|>{content}<|user_end|>"
                elif role == "assistant":
                    walkthrough += f"<|assistant_start|>{content}<|assistant_end|>"

            with open("son_zafiyet.txt", "w", encoding="utf-8") as f:
                f.write(walkthrough)

            print("\n>>> [BAŞARILI] Konuşma 'son_zafiyet.txt' dosyasına Apertus formatında kaydedildi! <<<\n")
            continue

        if not user_prompt.strip():
            continue

        # 1. Kullanıcı mesajını ekle
        messages.append({"role": "user", "content": user_prompt})

        # 2. API çağrısı
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.2,
        )

        reply = response.choices[0].message.content
        
        # 3. Asistan cevabını ekle
        messages.append({"role": "assistant", "content": reply})

        print(f"\nApertus: {reply}\n{'-'*40}\n")

    except KeyboardInterrupt:
        print("\nÇıkış yapıldı.")
        break
    except Exception as e:
        print(f"\nHata oluştu: {e}\n")  