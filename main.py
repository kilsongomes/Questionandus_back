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
from typing import Optional, Dict, Any
from PIL import Image
from openai import OpenAI
from dotenv import load_dotenv
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
import io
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


'''USER_PROMPT = """Corrija detalhadamente as questões que aparecem na imagem.
Se encontrar múltiplas questões, numere-as .
Formato sugerido:

# Questão N
**Enunciado(extraído): ** ...
**Resposta do aluno(se houver): ** ...
**Correção & Comentários: ** ...
**Gabarito / Solução esperada: ** ...
**Nota(0-1 ou 0-10, escolha um critério e seja consistente): ** ...

# Resumo final
- Total de questões: X
- Acertos: Y
- Erros: Z
- Observações gerais: ...
"""'''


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
    correction: Optional[Dict[str, Any]] = None
    # pdf_base64: Optional[str] = None  # 🆕 PDF em base64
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

# Função para gerar PDF da correção


def generate_correction_pdf(correction_text: str, student_name: str, discipline: str) -> bytes:
    """Gera um PDF formatado com a correção"""
    print(f"📄 Gerando PDF para {student_name} - {discipline}")

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=0.5*inch)

    styles = getSampleStyleSheet()

    # Estilos personalizados
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=16,
        spaceAfter=12,
        textColor=colors.HexColor('#2E86AB'),
        alignment=1  # Center
    )

    header_style = ParagraphStyle(
        'HeaderStyle',
        parent=styles['Heading2'],
        fontSize=12,
        textColor=colors.HexColor('#555555'),
        spaceAfter=6
    )

    content_style = ParagraphStyle(
        'ContentStyle',
        parent=styles['Normal'],
        fontSize=10,
        spaceAfter=6,
        leading=14
    )

    story = []

    # Cabeçalho
    story.append(Paragraph("RELATÓRIO DE CORREÇÃO", title_style))
    story.append(Spacer(1, 0.1*inch))

    # Informações do aluno
    info_data = [
        ["Aluno:", student_name],
        ["Disciplina:", discipline],
        ["Data:", datetime.now().strftime("%d/%m/%Y %H:%M")],
        ["Corretor:", "Sistema Questionandus IA"]
    ]

    info_table = Table(info_data, colWidths=[1.5*inch, 4*inch])
    info_table.setStyle(TableStyle([
        ('FONT', (0, 0), (-1, -1), 'Helvetica', 9),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F8F9FA')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
        ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
        ('ALIGN', (1, 0), (1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 1, colors.grey),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.grey),
    ]))

    story.append(info_table)
    story.append(Spacer(1, 0.3*inch))

    # Conteúdo da correção
    story.append(Paragraph("CORREÇÃO DETALHADA", header_style))

    # Processa o texto da correção
    lines = correction_text.split('\n')
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if line.startswith('### '):
            story.append(Paragraph(f"<b>{line[4:]}</b>", content_style))
        elif line.startswith('**') and line.endswith('**'):
            story.append(Paragraph(f"<b>{line[2:-2]}</b>", content_style))
        elif line.startswith('- '):
            story.append(Paragraph(f"• {line[2:]}", content_style))
        else:
            story.append(Paragraph(line, content_style))

        story.append(Spacer(1, 0.05*inch))

    doc.build(story)
    buffer.seek(0)
    pdf_data = buffer.getvalue()

    print(f"✅ PDF gerado com sucesso! Tamanho: {len(pdf_data)} bytes")

    # 🎯 VERIFICA SE O PDF TEM CONTEÚDO
    if len(pdf_data) == 0:
        print("❌ ATENÇÃO: PDF gerado está vazio!")
    else:
        print(f"📊 PDF tem {len(pdf_data)} bytes")

    return pdf_data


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
            response_format={"type": "json_object"},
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

        # Gera o PDF
        # print("📄 Gerando PDF...")
        # pdf_data = generate_correction_pdf(result, "Aluno", "Matemática")
        # pdf_base64 = base64.b64encode(pdf_data).decode('utf-8')
        print("✅ PDF gerado com sucesso")

        return CorrectionResponse(
            success=True,
            correction=result_json,
            # pdf_base64=pdf_base64,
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
