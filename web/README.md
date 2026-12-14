# Cortex web

React, Vite and Tailwind. The browser talks to `/api`, which Vite forwards to the FastAPI server.

```
docker compose up -d                  # from the repo root
uv run python -m cortex.api           # API on 127.0.0.1:8000
cd web && npm install && npm run dev  # UI on http://localhost:5173
```

Set `API_URL` when the API runs somewhere else: `API_URL=http://127.0.0.1:8002 npm run dev`.
