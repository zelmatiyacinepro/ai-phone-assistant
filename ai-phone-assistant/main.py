from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import openai
import pinecone
import os
from datetime import datetime
import httpx
from twilio.twiml import VoiceResponse
from twilio.rest import Client
import asyncio
import json
from typing import List
import uvicorn

# Configuration
app = FastAPI(title="AI Phone Assistant")

# CORS pour le frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Variables d'environnement (à configurer)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
GOOGLE_CALENDAR_CREDENTIALS = os.getenv("GOOGLE_CALENDAR_CREDENTIALS")

# Clients API
openai.api_key = OPENAI_API_KEY
twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# Pinecone setup
pinecone.init(api_key=PINECONE_API_KEY, environment="us-east1-gcp")
index_name = "company-docs"
if index_name not in pinecone.list_indexes():
    pinecone.create_index(index_name, dimension=1536)
index = pinecone.Index(index_name)

# État des appels en cours
active_calls = {}

@app.get("/")
async def root():
    return {"message": "AI Phone Assistant API is running"}

@app.post("/webhook/voice")
async def handle_voice_call(request: Request):
    """Webhook Twilio pour gérer les appels entrants"""
    form = await request.form()
    call_sid = form.get("CallSid")
    from_number = form.get("From")
    
    # Initialiser la conversation
    active_calls[call_sid] = {
        "from": from_number,
        "started": datetime.now(),
        "context": []
    }
    
    response = VoiceResponse()
    
    # Message d'accueil
    welcome_msg = """Bonjour, vous êtes bien connecté à notre assistante virtuelle. 
    Je peux vous renseigner sur nos services et prendre vos rendez-vous. 
    Comment puis-je vous aider ?"""
    
    # Convertir en audio et lire
    response.say(welcome_msg, voice='alice', language='fr-FR')
    
    # Écouter la réponse de l'utilisateur
    response.record(
        action='/webhook/process-speech',
        method='POST',
        max_length=30,
        play_beep=False,
        transcribe=True,
        transcribe_callback='/webhook/transcription'
    )
    
    return Response(content=str(response), media_type="application/xml")

@app.post("/webhook/process-speech")
async def process_speech(request: Request):
    """Traiter l'audio transcrit de l'utilisateur"""
    form = await request.form()
    call_sid = form.get("CallSid")
    recording_url = form.get("RecordingUrl")
    
    if call_sid not in active_calls:
        return Response("Call not found", status_code=404)
    
    response = VoiceResponse()
    
    try:
        # Télécharger l'enregistrement audio
        async with httpx.AsyncClient() as client:
            audio_response = await client.get(recording_url + ".mp3")
            audio_data = audio_response.content
        
        # Transcription avec Whisper
        transcription = await transcribe_audio(audio_data)
        user_message = transcription.strip()
        
        if user_message:
            # Ajouter au contexte
            active_calls[call_sid]["context"].append({
                "role": "user", 
                "content": user_message
            })
            
            # Générer réponse avec RAG
            ai_response = await generate_ai_response(user_message, call_sid)
            
            # Ajouter la réponse au contexte
            active_calls[call_sid]["context"].append({
                "role": "assistant", 
                "content": ai_response
            })
            
            # Convertir en parole
            response.say(ai_response, voice='alice', language='fr-FR')
            
            # Continuer à écouter
            response.record(
                action='/webhook/process-speech',
                method='POST',
                max_length=30,
                play_beep=False,
                transcribe=True
            )
        else:
            response.say("Je n'ai pas bien compris. Pouvez-vous répéter ?", 
                        voice='alice', language='fr-FR')
            response.record(
                action='/webhook/process-speech',
                method='POST',
                max_length=30,
                play_beep=False,
                transcribe=True
            )
            
    except Exception as e:
        print(f"Erreur traitement audio: {e}")
        response.say("Désolé, j'ai rencontré un problème technique.", 
                    voice='alice', language='fr-FR')
        response.hangup()
    
    return Response(content=str(response), media_type="application/xml")

async def transcribe_audio(audio_data: bytes) -> str:
    """Transcrire l'audio avec Whisper"""
    try:
        # Sauvegarder temporairement le fichier
        with open("temp_audio.mp3", "wb") as f:
            f.write(audio_data)
        
        # Transcription OpenAI Whisper
        with open("temp_audio.mp3", "rb") as audio_file:
            transcript = openai.Audio.transcribe(
                model="whisper-1",
                file=audio_file,
                language="fr"
            )
        
        # Nettoyer le fichier temporaire
        os.remove("temp_audio.mp3")
        
        return transcript.text
    except Exception as e:
        print(f"Erreur transcription: {e}")
        return ""

async def generate_ai_response(user_message: str, call_sid: str) -> str:
    """Générer réponse IA avec RAG"""
    try:
        # 1. Recherche dans la base documentaire
        relevant_docs = await search_documents(user_message)
        
        # 2. Construire le contexte
        context = active_calls[call_sid]["context"]
        
        # 3. Prompt avec RAG
        system_prompt = f"""Tu es une assistante téléphonique professionnelle.
        
Informations sur l'entreprise:
{relevant_docs}

Instructions:
- Réponds de manière naturelle et professionnelle
- Utilise les informations fournies pour répondre précisément
- Si l'utilisateur veut prendre rendez-vous, propose des créneaux
- Reste concis (max 2-3 phrases par réponse)
- Parle français naturellement

Conversation en cours:"""

        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(context[-6:])  # Garder les 6 derniers messages
        messages.append({"role": "user", "content": user_message})
        
        # 4. Appel OpenAI
        response = openai.ChatCompletion.create(
            model="gpt-4",
            messages=messages,
            max_tokens=150,
            temperature=0.7
        )
        
        ai_response = response.choices[0].message.content.strip()
        
        # 5. Détecter demande de rendez-vous
        if any(word in user_message.lower() for word in ["rendez-vous", "rdv", "réserver", "booking"]):
            calendar_info = await handle_appointment_request(user_message, call_sid)
            if calendar_info:
                ai_response += f" {calendar_info}"
        
        return ai_response
        
    except Exception as e:
        print(f"Erreur génération réponse: {e}")
        return "Je rencontre actuellement des difficultés techniques. Puis-je vous rappeler ?"

async def search_documents(query: str) -> str:
    """Recherche sémantique dans Pinecone"""
    try:
        # Générer embedding de la query
        embedding_response = openai.Embedding.create(
            input=query,
            model="text-embedding-ada-002"
        )
        query_embedding = embedding_response.data[0].embedding
        
        # Rechercher dans Pinecone
        results = index.query(
            vector=query_embedding,
            top_k=3,
            include_metadata=True
        )
        
        # Extraire les documents pertinents
        relevant_docs = []
        for match in results.matches:
            if match.score > 0.7:  # Seuil de pertinence
                relevant_docs.append(match.metadata.get('text', ''))
        
        return '\n'.join(relevant_docs) if relevant_docs else "Aucune information spécifique trouvée."
        
    except Exception as e:
        print(f"Erreur recherche documents: {e}")
        return "Informations générales sur nos services disponibles."

async def handle_appointment_request(user_message: str, call_sid: str) -> str:
    """Gérer les demandes de rendez-vous"""
    # Ici vous intégreriez Google Calendar ou Calendly
    # Pour le MVP, on simule
    available_slots = [
        "demain à 14h",
        "jeudi à 10h30",
        "vendredi à 16h"
    ]
    
    return f"Voici nos créneaux disponibles: {', '.join(available_slots)}. Lequel vous convient ?"

@app.post("/upload-documents")
async def upload_documents(files: List[UploadFile] = File(...)):
    """Upload et indexation de documents pour le RAG"""
    try:
        for file in files:
            content = await file.read()
            text = content.decode('utf-8')
            
            # Diviser en chunks
            chunks = split_text(text, chunk_size=1000)
            
            # Générer embeddings et stocker
            for i, chunk in enumerate(chunks):
                embedding_response = openai.Embedding.create(
                    input=chunk,
                    model="text-embedding-ada-002"
                )
                embedding = embedding_response.data[0].embedding
                
                # Stocker dans Pinecone
                index.upsert([{
                    "id": f"{file.filename}_{i}",
                    "values": embedding,
                    "metadata": {"text": chunk, "source": file.filename}
                }])
        
        return {"message": f"{len(files)} documents indexés avec succès"}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur upload: {str(e)}")

def split_text(text: str, chunk_size: int = 1000) -> List[str]:
    """Diviser le texte en chunks"""
    words = text.split()
    chunks = []
    current_chunk = []
    current_size = 0
    
    for word in words:
        if current_size + len(word) > chunk_size and current_chunk:
            chunks.append(' '.join(current_chunk))
            current_chunk = [word]
            current_size = len(word)
        else:
            current_chunk.append(word)
            current_size += len(word) + 1
    
    if current_chunk:
        chunks.append(' '.join(current_chunk))
    
    return chunks

@app.get("/calls")
async def get_active_calls():
    """Obtenir la liste des appels actifs"""
    return {"active_calls": len(active_calls), "calls": active_calls}

@app.delete("/calls/{call_sid}")
async def end_call(call_sid: str):
    """Terminer un appel"""
    if call_sid in active_calls:
        del active_calls[call_sid]
        return {"message": "Appel terminé"}
    return {"message": "Appel non trouvé"}

# Servir le frontend statique
app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="frontend")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)