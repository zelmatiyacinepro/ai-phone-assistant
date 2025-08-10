import React, { useState, useEffect } from 'react';
import './App.css';

const API_BASE = process.env.NODE_ENV === 'production' 
  ? '' 
  : 'http://localhost:8000';

function App() {
  const [activeCalls, setActiveCalls] = useState({});
  const [documents, setDocuments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState([]);

  // Polling des appels actifs
  useEffect(() => {
    const fetchCalls = async () => {
      try {
        const response = await fetch(`${API_BASE}/calls`);
        const data = await response.json();
        setActiveCalls(data.calls || {});
      } catch (error) {
        console.error('Erreur récupération appels:', error);
      }
    };

    fetchCalls();
    const interval = setInterval(fetchCalls, 2000); // Refresh toutes les 2s
    return () => clearInterval(interval);
  }, []);

  const handleFileSelect = (event) => {
    setSelectedFiles(Array.from(event.target.files));
  };

  const handleUploadDocuments = async () => {
    if (selectedFiles.length === 0) return;

    setUploading(true);
    const formData = new FormData();
    
    selectedFiles.forEach(file => {
      formData.append('files', file);
    });

    try {
      const response = await fetch(`${API_BASE}/upload-documents`, {
        method: 'POST',
        body: formData,
      });

      if (response.ok) {
        const result = await response.json();
        alert(result.message);
        setSelectedFiles([]);
        // Reset file input
        document.getElementById('fileInput').value = '';
      } else {
        const error = await response.json();
        alert(`Erreur: ${error.detail}`);
      }
    } catch (error) {
      alert(`Erreur upload: ${error.message}`);
    } finally {
      setUploading(false);
    }
  };

  const endCall = async (callSid) => {
    try {
      const response = await fetch(`${API_BASE}/calls/${callSid}`, {
        method: 'DELETE',
      });
      
      if (response.ok) {
        // Refresh calls list
        const callsResponse = await fetch(`${API_BASE}/calls`);
        const data = await callsResponse.json();
        setActiveCalls(data.calls || {});
      }
    } catch (error) {
      console.error('Erreur fin appel:', error);
    }
  };

  const formatTime = (dateStr) => {
    return new Date(dateStr).toLocaleTimeString('fr-FR');
  };

  const formatDuration = (startTime) => {
    const start = new Date(startTime);
    const now = new Date();
    const duration = Math.floor((now - start) / 1000);
    const minutes = Math.floor(duration / 60);
    const seconds = duration % 60;
    return `${minutes}:${seconds.toString().padStart(2, '0')}`;
  };

  return (
    <div className="app">
      <header className="app-header">
        <h1>🤖 Secrétaire Téléphonique IA</h1>
        <p>Tableau de bord en temps réel</p>
      </header>

      <main className="main-content">
        {/* Section des appels actifs */}
        <section className="calls-section">
          <h2>📞 Appels en cours ({Object.keys(activeCalls).length})</h2>
          
          {Object.keys(activeCalls).length === 0 ? (
            <div className="no-calls">
              <p>Aucun appel actif</p>
              <div className="phone-number-info">
                <h3>Numéro à appeler pour tester :</h3>
                <p className="phone-number">+33 X XX XX XX XX</p>
                <small>Configurez votre numéro Twilio dans les variables d'environnement</small>
              </div>
            </div>
          ) : (
            <div className="calls-grid">
              {Object.entries(activeCalls).map(([callSid, callData]) => (
                <div key={callSid} className="call-card">
                  <div className="call-header">
                    <span className="call-status">🟢 En ligne</span>
                    <button 
                      className="end-call-btn"
                      onClick={() => endCall(callSid)}
                    >
                      Terminer
                    </button>
                  </div>
                  
                  <div className="call-info">
                    <p><strong>De :</strong> {callData.from}</p>
                    <p><strong>Début :</strong> {formatTime(callData.started)}</p>
                    <p><strong>Durée :</strong> {formatDuration(callData.started)}</p>
                  </div>

                  {callData.context && callData.context.length > 0 && (
                    <div className="conversation">
                      <h4>Conversation :</h4>
                      <div className="messages">
                        {callData.context.slice(-4).map((msg, idx) => (
                          <div 
                            key={idx} 
                            className={`message ${msg.role}`}
                          >
                            <strong>{msg.role === 'user' ? '👤' : '🤖'}</strong>
                            <span>{msg.content}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Section de gestion des documents */}
        <section className="documents-section">
          <h2>📚 Base de connaissances</h2>
          
          <div className="upload-area">
            <h3>Ajouter des documents</h3>
            <div className="file-input-container">
              <input
                id="fileInput"
                type="file"
                multiple
                accept=".txt,.md,.pdf"
                onChange={handleFileSelect}
                className="file-input"
              />
              <label htmlFor="fileInput" className="file-input-label">
                📁 Sélectionner des fichiers
              </label>
            </div>
            
            {selectedFiles.length > 0 && (
              <div className="selected-files">
                <h4>Fichiers sélectionnés :</h4>
                <ul>
                  {selectedFiles.map((file, idx) => (
                    <li key={idx}>
                      {file.name} ({(file.size / 1024).toFixed(1)} KB)
                    </li>
                  ))}
                </ul>
                
                <button
                  onClick={handleUploadDocuments}
                  disabled={uploading}
                  className="upload-btn"
                >
                  {uploading ? 'Upload en cours...' : 'Uploader et Indexer'}
                </button>
              </div>
            )}
          </div>

          <div className="instructions">
            <h4>Instructions :</h4>
            <ul>
              <li>Uploadez des fichiers texte (.txt, .md) contenant les informations sur votre entreprise</li>
              <li>Les documents seront automatiquement indexés pour le système RAG</li>
              <li>L'IA utilisera ces informations pour répondre aux questions des appelants</li>
            </ul>
          </div>
        </section>

        {/* Section de configuration */}
        <section className="config-section">
          <h2>⚙️ Configuration</h2>
          
          <div className="config-grid">
            <div className="config-card">
              <h3>Twilio</h3>
              <p>Configuration du service de téléphonie</p>
              <div className="status">
                {process.env.TWILIO_ACCOUNT_SID ? '✅ Configuré' : '❌ Non configuré'}
              </div>
            </div>
            
            <div className="config-card">
              <h3>OpenAI</h3>
              <p>API pour IA et transcription</p>
              <div className="status">
                {process.env.OPENAI_API_KEY ? '✅ Configuré' : '❌ Non configuré'}
              </div>
            </div>
            
            <div className="config-card">
              <h3>Pinecone</h3>
              <p>Base vectorielle pour RAG</p>
              <div className="status">
                {process.env.PINECONE_API_KEY ? '✅ Configuré' : '❌ Non configuré'}
              </div>
            </div>
          </div>
        </section>

        {/* Section statistiques */}
        <section className="stats-section">
          <h2>📊 Statistiques</h2>
          
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-number">{Object.keys(activeCalls).length}</div>
              <div className="stat-label">Appels actifs</div>
            </div>
            
            <div className="stat-card">
              <div className="stat-number">0</div>
              <div className="stat-label">Appels aujourd'hui</div>
            </div>
            
            <div className="stat-card">
              <div className="stat-number">{documents.length}</div>
              <div className="stat-label">Documents indexés</div>
            </div>
          </div>
        </section>
      </main>

      <footer className="app-footer">
        <p>Secrétaire Téléphonique IA - MVP v1.0</p>
      </footer>
    </div>
  );
}

export default App;