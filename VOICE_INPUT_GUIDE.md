# 🎤 Voice Input Feature Guide

## Overview
The Multimodal RAG system now supports **voice input**, allowing you to speak your questions instead of typing them. Audio is transcribed using faster-whisper and then processed through the RAG pipeline, just like ChatGPT's voice mode.

---

## 🚀 Quick Start

### 1. Start the API
```bash
./scripts/start_api.sh
```

### 2. Start the Voice-Enabled UI
```bash
./scripts/start_voice_ui.sh
```

Or manually:
```bash
streamlit run src/ui/streamlit_voice_app.py
```

### 3. Enable Voice Mode
1. Open http://localhost:8501
2. In the sidebar, toggle **"Enable Voice Mode"**
3. Click the microphone icon to record your question
4. Your audio will be transcribed and sent to the RAG system

---

## 📋 Features

### Voice Input Flow
```
You speak 🎤 → Audio recorded → Transcribed by Whisper →
RAG processes text → Answer with citations ✅
```

### Supported Audio Formats
- ✅ WebM (browser recording)
- ✅ MP3
- ✅ WAV
- ✅ M4A
- ✅ OGG
- ✅ FLAC

### Transcription Engine
- **Model**: faster-whisper (4x faster than vanilla Whisper)
- **Default**: large-v3 (best accuracy)
- **Languages**: 100+ languages auto-detected
- **Speed**: Real-time transcription on CPU

---

## 🔧 API Endpoint

### POST `/transcribe`
Transcribe audio file to text.

**Request:**
```bash
curl -X POST "http://localhost:8000/transcribe" \
  -H "X-API-Key: demo-key-123" \
  -F "file=@recording.webm"
```

**Response:**
```json
{
  "text": "What are the main features of the system?",
  "language": "en",
  "duration": 3.5,
  "segments": [
    {
      "start": 0.0,
      "end": 3.5,
      "text": "What are the main features of the system?"
    }
  ]
}
```

---

## 💻 UI Usage

### Text Mode (Default)
- Type your question in the chat input
- Press Enter to submit
- View answer with citations

### Voice Mode
1. **Enable**: Toggle "Enable Voice Mode" in sidebar
2. **Record**: Click the microphone icon
3. **Speak**: Record your question
4. **Auto-submit**: Audio is automatically transcribed and submitted
5. **View**: See transcription + answer with citations

### Voice Message Indicators
- Messages from voice input show a 🎤 indicator
- Transcription is displayed for verification
- Works seamlessly with conversation memory

---

## ⚙️ Configuration

### Audio Processing Settings
Edit `.env`:
```env
# Audio Model
AUDIO_MODEL=large-v3        # Options: tiny, base, small, medium, large-v3
AUDIO_DEVICE=cpu            # Options: cpu, cuda
AUDIO_COMPUTE_TYPE=int8     # Options: int8, float16, float32

# For faster (but less accurate) transcription
# AUDIO_MODEL=base
# AUDIO_COMPUTE_TYPE=int8
```

### Performance Options

| Model | Speed | Accuracy | VRAM | Use Case |
|-------|-------|----------|------|----------|
| tiny | Very Fast | Low | 1GB | Quick testing |
| base | Fast | Medium | 1GB | Fast demos |
| small | Medium | Good | 2GB | Balanced |
| medium | Slower | Better | 5GB | Production |
| large-v3 | Slowest | Best | 10GB | Maximum accuracy |

---

## 🎯 Use Cases

### 1. Hands-Free Document Q&A
- Ask questions while reviewing documents
- Perfect for accessibility
- Multi-language support

### 2. Mobile Usage
- Easier than typing on phone
- Quick voice queries
- Natural interaction

### 3. Meeting Notes
- Record questions during meetings
- Instant answers from knowledge base
- Conversation history preserved

### 4. Accessibility
- Voice input for users with typing difficulties
- Screen reader compatible
- Universal access

---

## 🔍 Architecture

### Backend Flow
```python
# 1. Audio Upload
audio_file → FastAPI endpoint

# 2. Transcription
AudioProcessor → faster-whisper → text

# 3. RAG Processing
text → HybridSearch → Rerank → LLM → answer

# 4. Response
answer + citations → UI
```

### Component Integration
```
┌─────────────────────────────────────┐
│         Streamlit UI (Voice)        │
│    🎤 Audio Recorder Widget         │
└─────────────────┬───────────────────┘
                  │ audio bytes
                  ▼
┌─────────────────────────────────────┐
│      FastAPI /transcribe            │
│    AudioProcessor (faster-whisper)  │
└─────────────────┬───────────────────┘
                  │ text
                  ▼
┌─────────────────────────────────────┐
│         RAG Pipeline                │
│  Search → Rerank → Memory → LLM     │
└─────────────────┬───────────────────┘
                  │ answer + citations
                  ▼
┌─────────────────────────────────────┐
│         User Interface              │
│    Display with voice indicator     │
└─────────────────────────────────────┘
```

---

## 🐛 Troubleshooting

### Audio Not Recording
**Issue**: Microphone not working in browser
**Fix**:
- Grant microphone permissions to browser
- Use HTTPS (required for microphone access)
- Check browser compatibility (Chrome, Firefox recommended)

### Slow Transcription
**Issue**: Transcription taking too long
**Fix**:
```env
# Use smaller model
AUDIO_MODEL=base
AUDIO_COMPUTE_TYPE=int8
```

### Language Not Detected
**Issue**: Wrong language transcribed
**Fix**: Audio transcription auto-detects language, but you can specify:
```python
# In audio_endpoint.py, modify transcribe_audio call:
result = audio_processor.transcribe_audio(tmp_path, language="en")
```

### Low Audio Quality
**Issue**: Transcription accuracy poor
**Fix**:
- Use better microphone
- Record in quiet environment
- Speak clearly and at normal pace
- Use `large-v3` model for best accuracy

---

## 📊 Performance

### Transcription Speed
| Model | CPU (seconds) | GPU (seconds) | For 30s audio |
|-------|---------------|---------------|---------------|
| tiny | 2s | 0.5s | Very Fast |
| base | 3s | 0.8s | Fast |
| small | 5s | 1.2s | Medium |
| medium | 10s | 2.5s | Slower |
| large-v3 | 20s | 5s | Slowest |

### Resource Usage
- **Memory**: 1-10GB depending on model
- **CPU**: 2-4 cores recommended
- **GPU**: Optional but 10x faster
- **Network**: Minimal (audio uploaded once)

---

## 🔐 Security

### Audio Privacy
- Audio files are temporarily stored
- Automatically deleted after transcription
- No audio is permanently retained
- Transcriptions follow same privacy as text queries

### Best Practices
1. Use HTTPS in production
2. Implement rate limiting on `/transcribe` endpoint
3. Set max audio duration limits
4. Sanitize transcribed text
5. Audit voice query logs

---

## 🎨 Customization

### Custom Audio Recorder
Replace Streamlit's `audio_input` with custom HTML/JS:
```python
# Custom audio recorder component
import streamlit.components.v1 as components

audio_html = """
<button id="record">🎤 Record</button>
<script>
  // Custom recording logic
</script>
"""
components.html(audio_html)
```

### Language Selection
Add language dropdown:
```python
language = st.selectbox(
    "Transcription Language",
    ["auto", "en", "es", "fr", "de", "zh"]
)
```

### Voice Commands
Implement command detection:
```python
if transcribed_text.lower().startswith("search for"):
    # Route to search instead of chat
    query = transcribed_text[10:]
    results = search_documents(query)
```

---

## 📚 Additional Resources

### Documentation
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [Streamlit audio_input](https://docs.streamlit.io/library/api-reference/widgets/st.audio_input)
- [OpenAI Whisper](https://github.com/openai/whisper)

### Examples
- `src/api/audio_endpoint.py` - Transcription endpoint
- `src/ui/streamlit_voice_app.py` - Voice-enabled UI
- `src/ingestion/media_processors.py` - AudioProcessor class

---

## ✅ Testing

### Test Transcription Endpoint
```bash
# Record a test audio file
# Then test the API:
curl -X POST "http://localhost:8000/transcribe" \
  -H "X-API-Key: demo-key-123" \
  -F "file=@test_audio.webm"
```

### Test Voice UI
1. Open http://localhost:8501
2. Enable voice mode
3. Click microphone
4. Say: "What are the main features?"
5. Verify transcription appears
6. Verify answer is generated

---

## 🎉 Summary

**Voice Input** adds a powerful new interaction mode to the Multimodal RAG system:

✅ Natural voice interaction
✅ Accurate transcription (faster-whisper)
✅ Seamless integration with RAG pipeline
✅ Multi-language support (100+ languages)
✅ Conversation memory preserved
✅ Mobile-friendly
✅ Accessibility-enhanced

**Just like ChatGPT** - speak your questions and get intelligent answers! 🎤
