#!/usr/bin/env python
import os
import sys
import base64
import mimetypes
from pathlib import Path
from PIL import Image
from openai import OpenAI
from dotenv import load_dotenv

# Carrega variáveis do arquivo .env
load_dotenv()

SYSTEM_PROMPT = """Você é um corretor de provas de alta precisão.
- Extraia todas as questões presentes na imagem.
- Para cada questão, identifique: enunciado, alternativa(s) do aluno (se houver), resolução do aluno (se houver) e a sua correção com justificativa clara.
- Se não houver resposta do aluno, proponha uma correção/modelo de solução.
- Utilize matemática em Markdown (LaTeX inline entre $...$).
- Ao final, dê um resumo com: acertos, erros, pontos fortes, pontos a melhorar.
"""

USER_PROMPT = """Corrija detalhadamente as questões que aparecem na imagem. 
Se encontrar múltiplas questões, numere-as. 
Formato sugerido:

### Questão N
**Enunciado (extraído):** ...
**Resposta do aluno (se houver):** ...
**Correção & Comentários:** ...
**Gabarito / Solução esperada:** ...
**Nota (0-1 ou 0-10, escolha um critério e seja consistente):** ...

### Resumo final
- Total de questões: X
- Acertos: Y
- Erros: Z
- Observações gerais: ...
"""

# --- Aqui você controla quais imagens serão processadas ---
IMAGES_TO_PROCESS = [
    "assets/1000186549.jpg",
    # "assets/outra_imagem.png",   # basta descomentar para incluir
]

def image_to_base64(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime is None:
        with Image.open(path) as im:
            fmt = (im.format or "png").lower()
        mime = f"image/{fmt}"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime};base64,{b64}"

def main():
    if not IMAGES_TO_PROCESS:
        print("Nenhuma imagem declarada em IMAGES_TO_PROCESS.")
        sys.exit(1)

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("Erro: OPENAI_API_KEY não encontrada no .env")
        sys.exit(1)

    client = OpenAI(api_key=api_key)

    output_path = Path("correcao.md")
    with open(output_path, "w", encoding="utf-8") as out:
        for i, img in enumerate(IMAGES_TO_PROCESS, 1):
            img_path = Path(img)
            if not img_path.exists():
                print(f"Arquivo não encontrado: {img_path}")
                continue

            print(f"Processando imagem {i}/{len(IMAGES_TO_PROCESS)}: {img_path.name}")
            data_url = image_to_base64(img_path)

            completion = client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": USER_PROMPT},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    },
                ],
                temperature=0.0,
            )

            result = completion.choices[0].message.content or "Sem resposta."
            out.write(f"# Correção - {img_path.name}\n\n{result}\n\n---\n\n")

    print(f"Correções concluídas! Arquivo salvo em: {output_path}")

if __name__ == "__main__":
    main()
