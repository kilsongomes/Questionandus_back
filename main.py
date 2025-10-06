#!/usr/bin/env python
import os
import uuid
import uvicorn
import base64
import mimetypes
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from pathlib import Path
from PIL import Image
from openai import OpenAI
from dotenv import load_dotenv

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
    allow_origins=["*"],  # Em produção, substitua pelo domínio do seu app Flutter
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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

class CorrectionResponse(BaseModel):
    success: bool
    correction: Optional[str] = None
    error: Optional[str] = None
    request_id: str

def image_to_base64(image_data: bytes, mime_type: str = None) -> str:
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
    
    - **file**: Imagem da prova a ser corrigida (JPEG, PNG, etc.)
    """
    request_id = str(uuid.uuid4())
    
    # Validações iniciais
    if not file.content_type.startswith('image/'):
        raise HTTPException(status_code=400, detail="Arquivo deve ser uma imagem")
    
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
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
        image_data = await file.read()
        
        if len(image_data) == 0:
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "Arquivo de imagem vazio",
                    "request_id": request_id
                }
            )
        
        # Converte para base64
        mime_type = get_mime_type(image_data)
        data_url = image_to_base64(image_data, mime_type)
        
        # Inicializa cliente OpenAI
        client = OpenAI(api_key=api_key)
        
        # Envia para correção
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
        
        return CorrectionResponse(
            success=True,
            correction=result,
            request_id=request_id
        )
        
    except Exception as e:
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
    
    print(f"🚀 Iniciando Corretor de Provas API em http://{host}:{port}")
    print(f"📚 Documentação disponível em http://{host}:{port}/docs")
    
    uvicorn.run(
        app, 
        host=host, 
        port=port,
        log_level="info"
    )