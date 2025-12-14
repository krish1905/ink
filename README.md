# Ink by Interaction

**Intelligent PDF Form Auto-Fill powered by your Gmail data**

Ink connects to your Gmail account, builds a personal knowledge graph about you, and automatically fills PDF forms with your information. No more manually typing the same data into forms over and over.

---

## Features

### Gmail Integration
- Secure OAuth 2.0 authentication
- Read-only access to emails and contacts
- Extracts personal information from order confirmations, official documents, and more

### Knowledge Graph
- Neo4j-powered personal data store
- Extracts form-relevant data: name, address, phone, DOB, driver's license, vehicle info, etc.
- Learns from your emails automatically

### Smart Form Filling
- AI-powered field detection using Google Gemini 2.5 Flash
- Understands any PDF form layout (scanned or digital)
- Matches your data to form fields intelligently

### Clean UI
- Minimalist design inspired by Poke
- Simple Gmail authentication flow
- Edit detected fields before generating PDF

---

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   React + Vite  │────▶│  FastAPI        │────▶│  Neo4j          │
│   Frontend      │     │  Backend        │     │  Knowledge Graph│
└─────────────────┘     └─────────────────┘     └─────────────────┘
                               │
                               ▼
                        ┌─────────────────┐
                        │  Google APIs    │
                        │  Gmail + People │
                        └─────────────────┘
                               │
                               ▼
                        ┌─────────────────┐
                        │  Gemini 2.5     │
                        │  (OpenRouter)   │
                        └─────────────────┘
```

### Tech Stack
- **Frontend**: React 18, TypeScript, Vite
- **Backend**: FastAPI (Python 3.11+)
- **Database**: Neo4j 5.x (graph database)
- **AI/ML**: Google Gemini 2.5 Flash via OpenRouter
- **NLP**: spaCy for entity extraction
- **PDF**: PyMuPDF for rendering and text overlay

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- Docker (for Neo4j)
- Google Cloud Project with Gmail & People API enabled

### 1. Clone & Setup

```bash
git clone https://github.com/krish1905/ink.git
cd ink
```

### 2. Configure Environment

Create `.env` in the project root:

```env
# OpenRouter API (for Gemini)
OPENROUTER_API_KEY=sk-or-v1-your-key-here

# Google OAuth
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret

# Neo4j (defaults work with docker-compose)
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=password

# Optional: Langfuse for observability
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_HOST=https://us.cloud.langfuse.com
```

### 3. Start Neo4j

```bash
docker-compose up -d
```

### 4. Setup Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m spacy download en_core_web_lg
```

### 5. Start Backend

```bash
PYTHONPATH=/path/to/ink python -m uvicorn main:app --reload --port 8000
```

### 6. Setup & Start Frontend

```bash
cd frontend
npm install
npm run dev
```

### 7. Open App

Navigate to http://localhost:3000

---

## Google Cloud Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project
3. Enable APIs:
   - Gmail API
   - People API
4. Configure OAuth consent screen:
   - User type: External
   - Add scopes: `gmail.readonly`, `contacts.readonly`, `userinfo.email`, `userinfo.profile`
   - Add test users (your email)
5. Create OAuth 2.0 credentials:
   - Application type: Web application
   - Authorized redirect URI: `http://localhost:8000/api/auth/callback`
6. Copy Client ID and Client Secret to `.env`

---

## How It Works

### 1. Gmail Sync ("Learn About Me")
When you click "Learn About Me", Ink:
1. Fetches up to 1000 emails from the last 2 years
2. Prioritizes high-value emails (DMV, bank, insurance, employment)
3. Uses Gemini to extract form-relevant personal data
4. Stores everything in your personal knowledge graph

### 2. Form Filling
When you fill a form:
1. Paste the email JSON containing a PDF attachment
2. Gemini vision analyzes the PDF to detect all form fields
3. Your knowledge graph is queried to auto-fill matching fields
4. Review and edit values as needed
5. Download the filled PDF

### Data Extracted
- **Identity**: Full name, date of birth
- **Contact**: Phone numbers, email, address
- **Employment**: Employer, job title
- **Vehicle**: Make, model, year, license plate, VIN
- **Insurance**: Health and auto insurance providers/policies
- **Medical**: Doctor, pharmacy
- **Emergency**: Emergency contact info

---

## API Endpoints

### Authentication
- `GET /api/auth/login` - Start OAuth flow
- `GET /api/auth/callback` - OAuth callback
- `GET /api/auth/status?user_id=` - Check auth status
- `POST /api/auth/logout?user_id=` - Logout

### Profile
- `GET /api/profile?user_id=` - Get user profile
- `PUT /api/profile?user_id=` - Update profile
- `POST /api/profile/property?user_id=` - Add custom property

### Ingestion
- `POST /api/ingest?user_id=` - Trigger Gmail sync

### Form Filling
- `POST /api/analyze` - Analyze PDF and detect fields
- `POST /api/fill` - Generate filled PDF
- `POST /api/preview` - Preview filled PDF (base64)

### Knowledge Graph
- `GET /api/knowledge/contacts?user_id=` - Get contacts
- `GET /api/knowledge/entities?user_id=` - Get extracted entities
- `GET /api/knowledge/query?user_id=&field_label=` - Query for specific field

---

## Project Structure

```
ink/
├── backend/
│   ├── main.py                 # FastAPI app & routes
│   ├── config.py               # Environment config
│   ├── requirements.txt
│   └── services/
│       ├── google_auth.py      # OAuth handling
│       ├── gmail_service.py    # Gmail/People API
│       ├── knowledge_graph.py  # Neo4j operations
│       ├── ingestion.py        # Email processing pipeline
│       ├── entity_extractor.py # spaCy NER
│       ├── pdf_analyzer.py     # Gemini vision for forms
│       ├── pdf_filler.py       # PDF text overlay
│       └── embeddings.py       # Vector embeddings
├── frontend/
│   ├── src/
│   │   ├── App.tsx             # Main React component
│   │   ├── App.css             # Styles
│   │   └── main.tsx            # Entry point
│   ├── public/
│   │   ├── logo.svg            # Interaction logo
│   │   └── night-sky.jpg       # Background image
│   ├── package.json
│   └── vite.config.ts
├── docker-compose.yml          # Neo4j container
├── .env                        # Environment variables
└── README.md
```

---

## Security & Privacy

- **Read-only access**: Ink only reads emails, never sends or modifies
- **Local storage**: All data stored in your local Neo4j instance
- **No data sharing**: Your information never leaves your machine
- **Token encryption**: OAuth tokens stored securely
- **Scoped permissions**: Minimal required Google API scopes

---

## Development

### Running Tests
```bash
cd backend
pytest
```

### Code Style
```bash
# Backend
ruff check backend/
ruff format backend/

# Frontend
cd frontend
npm run lint
```

### Building for Production

```bash
# Frontend
cd frontend
npm run build

# Backend (with gunicorn)
gunicorn main:app -w 4 -k uvicorn.workers.UvicornWorker
```

---

## Troubleshooting

### "Access blocked: poke has not completed Google verification"
Add your email as a test user in Google Cloud Console → OAuth consent screen → Test users

### Neo4j connection errors
Make sure Neo4j is running: `docker-compose up -d`

### Form text misaligned
The AI-detected coordinates may vary. Edit field values and regenerate if needed.

### No data extracted from emails
Click "Learn About Me" again. The system prioritizes emails with official/form-relevant content.

---

## License

MIT License - see LICENSE file

---

## Credits

Built for the Poke Technical Challenge by Interaction.

**Technologies:**
- [FastAPI](https://fastapi.tiangolo.com/)
- [React](https://react.dev/)
- [Neo4j](https://neo4j.com/)
- [Google Gemini](https://ai.google.dev/)
- [OpenRouter](https://openrouter.ai/)
- [PyMuPDF](https://pymupdf.readthedocs.io/)
- [spaCy](https://spacy.io/)
