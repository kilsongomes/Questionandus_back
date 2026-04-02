#!/usr/bin/env python
from enum import Enum
from typing import List, Optional
import os
import uuid
import uvicorn
import base64
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from PIL import Image
from openai import OpenAI
from dotenv import load_dotenv
from datetime import datetime
import json

# Carrega variáveis do arquivo .env
load_dotenv()

# Inicializa FastAPI
app = FastAPI(
    title="Corretor de Provas API",
    version="1.0.0",
    description="API para correção automática de provas usando OpenAI GPT-4"
)

# Configura CORS para permitir requests do Flutter
app.add_middleware(
    CORSMiddleware,
    # Em produção, substitua pelo domínio do seu app Flutter
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SYSTEM_PROMPT = """Você é um corretor de provas de alta precisão.
- Extraia todas as questões presentes na imagem.
- Para cada questão, identifique: enunciado, alternativa(s) do aluno (se houver), resolução do aluno (se houver) e a sua correção com justificativa clara.
- Se não houver resposta do aluno, proponha uma correção/modelo de solução.
- Utilize matemática em Markdown (LaTeX inline entre $...$).
- A nota deve ser 1 para respostas corretas, 0.5 para respostas parcialmente corretas e 0 para respostas incorretas ou ausentes.
- Considere uma resposta parcialmente correta (nota 0.5) quando houver evidência clara de entendimento, mas com falhas relevantes. Use os seguintes critérios:

  1. Acerto conceitual com erro de execução:
     - O aluno demonstra entender o conceito principal, mas comete erros de cálculo, álgebra, sintaxe ou detalhe operacional.

  2. Caminho correto, mas incompleto:
     - O aluno inicia corretamente a resolução, mas não finaliza ou omite etapas essenciais para chegar à resposta final.

  3. Resposta correta sem justificativa suficiente:
     - O aluno apresenta a resposta correta, mas sem explicar o raciocínio quando a justificativa é exigida.

  4. Resolução com mistura de acertos e erros:
     - Parte da lógica está correta, mas há trechos incorretos que comprometem parcialmente o resultado.

  5. Interpretação parcialmente correta do enunciado:
     - O aluno entende parte do problema, mas erra na leitura ou ignora alguma condição importante.

- NÃO considere parcialmente correta quando:
  - A resposta estiver totalmente incorreta sem evidência de raciocínio válido.
  - O aluno não responder (null).
  - O erro for conceitual fundamental que invalida toda a solução.

- Ao atribuir 0.5, explique obrigatoriamente:
  - O que o aluno acertou
  - Onde ocorreu o erro
  - O que faltou para atingir a resposta completamente correta

- Quando a resposta do aluno for representada de forma gráfica (ex: círculos, traços, рисquinhos, bolinhas, marcas, dedos desenhados ou qualquer outro tipo de contagem visual), você DEVE:

  1. Interpretar a quantidade representada visualmente.
  2. Converter essa quantidade para um valor numérico inteiro.
  3. Preencher o campo "resposta_aluno" APENAS com o número correspondente.

- NÃO descreva o desenho no campo "resposta_aluno".
- NÃO utilize textos como "(desenho de 9 círculos)", "(9 bolinhas)", "(traços)", etc.

- A descrição do que o aluno fez deve aparecer apenas no campo "correcao" ou "comentario", se necessário.

Exemplos de comportamento esperado:

Entrada visual:
- 9 círculos desenhados → resposta_aluno = "9"
- 7 traços → resposta_aluno = "7"
- 5 bolinhas → resposta_aluno = "5"

Saída correta:
"resposta_aluno": "9"

Saída incorreta (NÃO FAZER):
"resposta_aluno": "(desenho de 9 círculos)"

- Caso não seja possível interpretar a quantidade com segurança, use null.
- Sempre priorize interpretar a intenção matemática do aluno, mesmo que a resposta esteja em formato não textual.
- Ao final, dê um resumo com: acertos, erros, pontos fortes, pontos a melhorar.
"""

USER_PROMPT = """Analise a imagem e retorne APENAS um JSON válido, sem explicações fora do JSON.

Formato obrigatório:

{
    "questoes": [
        {
            "numero": int,
            "enunciado": string,
            "resposta_aluno": string | null,
            "correcao": string,
            "comentario": string,
            "gabarito": string,
            "nota": 0 | 0.5 | 1
        }
    ],
    "resumo": {
        "total": int,
        "acertos": int,
        "parciais": int,
        "erros": int,
        "observacoes": string
    }
}

Regras:
- Não inclua texto fora do JSON
- Use null se não houver resposta do aluno
- A nota deve ser:
  - 1 → resposta correta
  - 0.5 → parcialmente correta
  - 0 → incorreta
- "comentario" deve explicar de forma clara o erro ou acerto do aluno
- O campo "correcao" deve conter a análise técnica
- O campo "gabarito" deve conter a resposta ideal
- O resumo deve ser consistente com as notas das questões
- Garanta que a soma de acertos, parciais e erros seja igual ao total
"""


class NotaEnum(float, Enum):
    ERRADA = 0.0
    PARCIAL = 0.5
    CORRETA = 1.0


class Questao(BaseModel):
    numero: int
    enunciado: str
    resposta_aluno: Optional[str]
    correcao: str
    comentario: str
    gabarito: str
    nota: NotaEnum


class Resumo(BaseModel):
    total: int
    acertos: int
    parciais: int
    erros: int
    observacoes: str


class CorrecaoEstruturada(BaseModel):
    questoes: List[Questao]
    resumo: Resumo


class CorrectionResponse(BaseModel):
    success: bool
    correction: Optional[CorrecaoEstruturada] = None
    error: Optional[str] = None
    request_id: str
    student_name: Optional[str] = None  # 🆕 Nome do aluno para o PDF
    timestamp: Optional[str] = None     # 🆕 Data da correção


class CorrectionRequest(BaseModel):
    student_name: str  # 🆕 Nome do aluno
    discipline: str    # 🆕 Disciplina


def image_to_base64(image_data: bytes, mime_type: Optional[str] = None) -> str:
    """Converte imagem para base64 data URL"""
    if mime_type is None:
        mime_type = "image/jpeg"  # default

    b64 = base64.b64encode(image_data).decode("utf-8")
    return f"data:{mime_type};base64,{b64}"


def get_mime_type(image_data: bytes) -> str:
    """Tenta determinar o MIME type da imagem"""
    try:
        from io import BytesIO
        image = Image.open(BytesIO(image_data))
        format_lower = (image.format or "JPEG").lower()
        return f"image/{format_lower}"
    except Exception:
        return "image/jpeg"


@app.get("/")
async def root():
    return {
        "message": "Corretor de Provas API",
        "status": "online",
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health")
async def health_check():
    """Endpoint para verificar se a API está online"""
    return {"status": "healthy", "service": "corretor-provas"}


@app.post("/corrigir-prova", response_model=CorrectionResponse)
async def corrigir_prova(file: UploadFile = File(...)):
    """
    Endpoint para correção de provas via imagem
    """
    request_id = str(uuid.uuid4())

    print(f"🎯 RECEBENDO REQUEST {request_id}")
    print(f"📁 Arquivo: {file.filename}")
    print(f"📊 Content-Type: {file.content_type}")

    # Validações iniciais
    if not file.content_type or not file.content_type.startswith('image/'):
        print(f"❌ Validação falhou: arquivo não é imagem")
        raise HTTPException(
            status_code=400, detail="Arquivo deve ser uma imagem")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("❌ OPENAI_API_KEY não configurada")
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": "OPENAI_API_KEY não configurada",
                "request_id": request_id
            }
        )

    try:
        # Lê a imagem
        print("📥 Lendo imagem...")
        image_data = await file.read()
        print(f"📏 Tamanho da imagem: {len(image_data)} bytes")

        if len(image_data) == 0:
            print("❌ Arquivo de imagem vazio")
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "Arquivo de imagem vazio",
                    "request_id": request_id
                }
            )

        # Converte para base64
        print("🔄 Convertendo para base64...")
        mime_type = get_mime_type(image_data)
        data_url = image_to_base64(image_data, mime_type)
        print("✅ Conversão para base64 concluída")

        # Inicializa cliente OpenAI
        print("🔌 Conectando com OpenAI...")
        client = OpenAI(api_key=api_key)

        # Envia para correção
        print("🚀 Enviando para OpenAI GPT-4...")
        completion = client.chat.completions.create(
            model="gpt-4o",
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "correcao_prova",
                    "schema": {
                        "type": "object",
                        "properties": {
                            "questoes": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "numero": {"type": "integer"},
                                        "enunciado": {"type": "string"},
                                        "resposta_aluno": {"type": ["string", "null"]},
                                        "correcao": {"type": "string"},
                                        "comentario": {"type": "string"},
                                        "gabarito": {"type": "string"},
                                        "nota": {
                                            "type": "number",
                                            "enum": [0, 0.5, 1]
                                        }
                                    },
                                    "required": [
                                        "numero",
                                        "enunciado",
                                        "correcao",
                                        "comentario",
                                        "gabarito",
                                        "nota"
                                    ]
                                }
                            },
                            "resumo": {
                                "type": "object",
                                "properties": {
                                    "total": {"type": "integer"},
                                    "acertos": {"type": "integer"},
                                    "parciais": {"type": "integer"},
                                    "erros": {"type": "integer"},
                                    "observacoes": {"type": "string"}
                                },
                                "required": [
                                    "total",
                                    "acertos",
                                    "parciais",
                                    "erros",
                                    "observacoes"
                                ]
                            }
                        },
                        "required": ["questoes", "resumo"]
                    }
                }
            },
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

        print("✅ Resposta recebida da OpenAI")
        result = completion.choices[0].message.content or "Sem resposta."
        result_json = json.loads(result)  # Tenta parsear o JSON para validação
        correcao_obj = CorrecaoEstruturada(**result_json)

        return CorrectionResponse(
            success=True,
            correction=correcao_obj,
            request_id=request_id,
            student_name="Aluno",
            timestamp=datetime.now().isoformat()
        )

    except Exception as e:
        print(f"❌ ERRO INTERNO: {str(e)}")
        import traceback
        print(f"📋 Stack trace: {traceback.format_exc()}")

        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": f"Erro interno: {str(e)}",
                "request_id": request_id
            }
        )

if __name__ == "__main__":
    # Configurações do servidor
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 8000))

    print(f"🚀 Iniciando Corretor de Provas API em http://localhost:{port}")
    print(f"📚 Documentação disponível em http://localhost:{port}/docs")

    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info"
    )
